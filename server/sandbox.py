#!/usr/bin/env python3
"""Run a program with the network taken away at the operating-system level.

    python3 sandbox.py <program> [args...]

This installs a seccomp filter on itself that makes the `socket` system call
fail, then replaces itself with <program> (os.execv). The filter is inherited
across the exec and cannot be lifted without privilege (seccomp sets
NO_NEW_PRIVS), so the program — and anything it starts — can create no network
socket of any kind: no TCP, no UDP, no DNS, nothing leaves the machine. File
access is left to the program's own confinement (for Node, its permission
model: server/studio.py passes --allow-fs-read/--allow-fs-write pointing only
at the one job folder).

This is the OS-isolated worker the drawing tool runs the agent's script in: a
real kernel boundary, not a lock inside the script engine. It is written in
Python only to reach libseccomp through ctypes; it holds nothing of the owner's
and makes no decisions. If the kernel cannot give us the block, we refuse to run
the program at all (fail closed) rather than run it with the network open.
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
  if len(argv) < 2:
    sys.stderr.write("usage: sandbox.py <program> [args...]\n")
    return 2
  try:
    install_network_block()
  except OSError as error:
    sys.stderr.write(f"sandbox: could not install the network block: {error}\n")
    return 3
  try:
    os.execv(argv[1], argv[1:])
  except OSError as error:
    sys.stderr.write(f"sandbox: could not start {argv[1]}: {error}\n")
    return 3


if __name__ == "__main__":
  raise SystemExit(main(sys.argv))
