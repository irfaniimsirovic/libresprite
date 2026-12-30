#!/usr/bin/env python3
"""Run a program inside a real operating-system boundary, then exec it.

    python3 sandbox.py <job-folder> <program> [args...]

This is the OS-isolated worker the drawing tool runs the agent's script in. Two
kernel boundaries are installed on this process — they are inherited across the
exec and cannot be lifted without privilege (both set NO_NEW_PRIVS) — and only
then is <program> started in its place:

  * Filesystem (Landlock): the process may read the system files a program needs
    to run (its binary and shared libraries), but every write is confined to the
    one job folder, and nothing outside that folder and the system paths can be
    read at all. The owner's other artwork, their data, and their sign-in are
    outside the boundary, so the script cannot reach them. This is a kernel LSM,
    not a lock inside the script engine, and it needs no root and no separate
    user: an unprivileged process restricts only itself.

  * Network (seccomp): the `socket` system call fails, so the program — and
    anything it starts — can create no network socket of any kind: no TCP, no
    UDP, no DNS, nothing leaves the machine.

If the kernel cannot give us either boundary we refuse to run the program at all
(fail closed) rather than run it unconfined. This file holds nothing of the
owner's and makes no decisions; it is written in Python only to reach the kernel
through ctypes.
"""
import ctypes
import ctypes.util
import os
import sys

# seccomp actions (linux/seccomp.h): allow everything by default, and turn the
# chosen system calls into a plain permission error so the caller sees a normal
# "network unavailable", not a kill.
SCMP_ACT_ALLOW = 0x7FFF0000
EPERM = 1

# Landlock syscalls (x86_64) and constants (linux/landlock.h).
NR_LANDLOCK_CREATE_RULESET = 444
NR_LANDLOCK_ADD_RULE = 445
NR_LANDLOCK_RESTRICT_SELF = 446
LANDLOCK_CREATE_RULESET_VERSION = 1 << 0
LANDLOCK_RULE_PATH_BENEATH = 1
PR_SET_NO_NEW_PRIVS = 38

# Every filesystem access right Landlock knows through ABI 5 (bits 0..15). The
# ruleset governs all of them, so any access a rule does not grant is denied.
_FS_BITS = {name: 1 << bit for bit, name in enumerate((
  "execute", "write_file", "read_file", "read_dir", "remove_dir", "remove_file",
  "make_char", "make_dir", "make_reg", "make_sock", "make_fifo", "make_block",
  "make_sym", "refer", "truncate", "ioctl_dev",
))}
# What a program may do under a read-only system path: run binaries, read files
# and directories, and the harmless device ioctls a runtime issues on startup.
FS_READ = _FS_BITS["execute"] | _FS_BITS["read_file"] | _FS_BITS["read_dir"] | _FS_BITS["ioctl_dev"]
# Everything, for the one job folder the worker owns.
FS_ALL = 0
for _bit in _FS_BITS.values():
  FS_ALL |= _bit

# Read-only system locations a runtime (Node and its shared libraries) needs to
# start. None of the owner's data lives here; /data is deliberately absent.
SYSTEM_READ_PATHS = ("/usr", "/lib", "/lib64", "/lib32", "/bin", "/sbin", "/etc", "/proc", "/dev")


class _RulesetAttr(ctypes.Structure):
  _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64)]


class _PathBeneathAttr(ctypes.Structure):
  _pack_ = 1
  _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def _libc():
  return ctypes.CDLL("libc.so.6", use_errno=True)


def _supported_fs_mask(libc):
  """The filesystem rights the running kernel's Landlock ABI actually supports.

  Asking the ruleset to govern a right the kernel does not know is rejected, so
  we discover the ABI version and keep only the rights it has. ABI 1 covers
  bits 0..12, ABI 2 adds refer (13), ABI 3 truncate (14), ABI 5 ioctl_dev (15).
  """
  abi = libc.syscall(NR_LANDLOCK_CREATE_RULESET, None, ctypes.c_size_t(0),
                     ctypes.c_uint32(LANDLOCK_CREATE_RULESET_VERSION))
  if abi < 1:
    raise OSError("the kernel does not support Landlock; refusing to run without a filesystem boundary")
  top = {1: 12, 2: 13, 3: 14, 4: 14}.get(abi, 15)
  mask = 0
  for bit in range(top + 1):
    mask |= 1 << bit
  return mask


def install_filesystem_block(job):
  """Confine this process and its exec children to `job` for writes and to the
  system read paths for reads, at the kernel. Raises on any failure so the
  caller can refuse to run without the boundary."""
  libc = _libc()
  mask = _supported_fs_mask(libc)
  attr = _RulesetAttr(FS_ALL & mask, 0)
  ruleset = libc.syscall(NR_LANDLOCK_CREATE_RULESET, ctypes.byref(attr),
                         ctypes.c_size_t(ctypes.sizeof(attr)), ctypes.c_uint32(0))
  if ruleset < 0:
    raise OSError(ctypes.get_errno(), "landlock_create_ruleset failed")
  try:
    def allow(path, access):
      try:
        handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
      except OSError:
        return  # a path that is not present here needs no rule
      try:
        rule = _PathBeneathAttr(access & mask, handle)
        if libc.syscall(NR_LANDLOCK_ADD_RULE, ctypes.c_int(ruleset),
                        ctypes.c_uint32(LANDLOCK_RULE_PATH_BENEATH),
                        ctypes.byref(rule), ctypes.c_uint32(0)) != 0:
          raise OSError(ctypes.get_errno(), f"landlock_add_rule({path}) failed")
      finally:
        os.close(handle)

    for path in SYSTEM_READ_PATHS:
      allow(path, FS_READ)
    # The job folder, and the one it lives in, with full rights: the worker reads
    # its input, writes its output, and makes temporary files, all inside here.
    allow(job, FS_ALL)
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
      raise OSError(ctypes.get_errno(), "prctl(NO_NEW_PRIVS) failed")
    if libc.syscall(NR_LANDLOCK_RESTRICT_SELF, ctypes.c_int(ruleset), ctypes.c_uint32(0)) != 0:
      raise OSError(ctypes.get_errno(), "landlock_restrict_self failed")
  finally:
    os.close(ruleset)


def _errno(code):
  return 0x00050000 | (code & 0xFFFF)


def _libseccomp():
  for name in ("libseccomp.so.2", "seccomp", "libseccomp.so"):
    found = ctypes.util.find_library(name) if "/" not in name and not name.endswith(".so.2") else name
    for candidate in (name, found):
      if not candidate:
        continue
      try:
        return ctypes.CDLL(candidate, use_errno=True)
      except OSError:
        continue
  return None


def install_network_block():
  """Block the `socket` syscall for this process and its exec children. Raises
  on any failure so the caller can refuse to run without the block."""
  lib = _libseccomp()
  if lib is None:
    raise OSError("libseccomp is not available; refusing to run without a network block")
  lib.seccomp_init.restype = ctypes.c_void_p
  lib.seccomp_init.argtypes = [ctypes.c_uint32]
  lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
  lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
  lib.seccomp_rule_add.restype = ctypes.c_int
  lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
  lib.seccomp_load.restype = ctypes.c_int
  lib.seccomp_load.argtypes = [ctypes.c_void_p]

  ctx = lib.seccomp_init(SCMP_ACT_ALLOW)
  if not ctx:
    raise OSError("seccomp_init failed")
  try:
    # Blocking socket() stops every network socket at the source: without one,
    # nothing can connect, send, or even resolve a name. AF_UNIX sockets go too,
    # which the drawing/rendering work never needs.
    nr = lib.seccomp_syscall_resolve_name(b"socket")
    if nr < 0:
      raise OSError("the kernel does not expose the socket syscall by name")
    if lib.seccomp_rule_add(ctx, _errno(EPERM), nr, 0) != 0:
      raise OSError("seccomp_rule_add(socket) failed")
    # socketcall is the old 32-bit multiplexer; block it too where it exists.
    old = lib.seccomp_syscall_resolve_name(b"socketcall")
    if old >= 0:
      lib.seccomp_rule_add(ctx, _errno(EPERM), old, 0)
    if lib.seccomp_load(ctx) != 0:
      raise OSError("seccomp_load failed")
  finally:
    # seccomp_release exists but the process is about to exec or exit; the loaded
    # filter lives in the kernel regardless, so freeing the builder is optional.
    release = getattr(lib, "seccomp_release", None)
    if release is not None:
      release.argtypes = [ctypes.c_void_p]
      release(ctx)


def main(argv):
  if len(argv) < 3:
    sys.stderr.write("usage: sandbox.py <job-folder> <program> [args...]\n")
    return 2
  job, program = argv[1], argv[2]
  if not os.path.isdir(job):
    sys.stderr.write(f"sandbox: job folder {job} does not exist\n")
    return 3
  try:
    install_filesystem_block(job)
  except OSError as error:
    sys.stderr.write(f"sandbox: could not install the filesystem boundary: {error}\n")
    return 3
  try:
    install_network_block()
  except OSError as error:
    sys.stderr.write(f"sandbox: could not install the network block: {error}\n")
    return 3
  try:
    os.execv(program, argv[2:])
  except OSError as error:
    sys.stderr.write(f"sandbox: could not start {program}: {error}\n")
    return 3


if __name__ == "__main__":
  raise SystemExit(main(sys.argv))
