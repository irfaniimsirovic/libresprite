"""Start LibreSprite locked into /data/libresprite/jail. Runs as root via sudo,
then gives that up: chroot, an unprivileged uid, no capabilities, no new
privileges. The program sees its own files and /drawings, nothing else."""
import ctypes, os, sys

ROOT, UID = "/data/libresprite/jail", 6100
LIBS = "/app/shared/lib:/app/shared/lib/gbm:/app/shared/lib/pulseaudio"
libc = ctypes.CDLL(None, use_errno=True)

os.closerange(3, 256)
# Möbius hands everything under /data back to its own user when it starts, so the
# folders LibreSprite writes to are claimed again on every run.
claimed = [f"{ROOT}/tmp", f"{ROOT}/drawings", f"{ROOT}/home"]
for folder, folders, files in os.walk(f"{ROOT}/home"):
  claimed += [f"{folder}/{name}" for name in folders + files]
for path in claimed:
  if os.lstat(path).st_uid != UID:
    os.chown(path, UID, 1000, follow_symlinks=False)
os.chroot(ROOT)
os.chdir("/drawings")
for cap in range(41):
  libc.prctl(24, cap, 0, 0, 0)  # PR_CAPBSET_DROP
os.setgroups([])
os.setresgid(UID, UID, UID)
os.setresuid(UID, UID, UID)
if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
  sys.exit("could not drop privileges")
os.umask(0o007)
os.execve(
  "/app/shared/lib/ld-linux-x86-64.so.2",
  ["ld-linux", "--library-path", LIBS, "/app/shared/bin/libresprite", *sys.argv[1:]],
  {"DISPLAY": ":77", "HOME": "/home", "XDG_CONFIG_HOME": "/home/.config",
   "XDG_RUNTIME_DIR": "/tmp", "LANG": "C.UTF-8", "PATH": "/app/bin"},
)
