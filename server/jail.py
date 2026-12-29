"""Start LibreSprite locked into /data/libresprite/jail, inside one job's own
folder. Runs as root via sudo, then gives that up: chroot, an unprivileged uid,
this app's group (so it reaches the job folder through the group, with no file
ever handed to root), no capabilities, no new privileges. The program sees its
own files and nothing else.

Each job brings its own folder with its own home and runtime dir (made by
server/studio.py as this app's user, setgid to the shared group), so jobs never
share state and there is nothing to reclaim with a recursive root chown."""
import ctypes, os, sys

ROOT, UID, GID = "/data/libresprite/jail", 6100, 1000
LIBS = "/app/shared/lib:/app/shared/lib/gbm:/app/shared/lib/pulseaudio"
libc = ctypes.CDLL(None, use_errno=True)

os.closerange(3, 256)
job = sys.argv[1]  # this job's folder, inside the jail, e.g. /tmp/art-xxxx
os.chroot(ROOT)
os.chdir(job)
for cap in range(41):
  libc.prctl(24, cap, 0, 0, 0)  # PR_CAPBSET_DROP
os.setgroups([])
os.setresgid(GID, GID, GID)
os.setresuid(UID, UID, UID)
if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
  sys.exit("could not drop privileges")
os.umask(0o007)
os.execve(
  "/app/shared/lib/ld-linux-x86-64.so.2",
  ["ld-linux", "--library-path", LIBS, "/app/shared/bin/libresprite", *sys.argv[2:]],
  {"DISPLAY": ":77", "HOME": f"{job}/home", "XDG_CONFIG_HOME": f"{job}/home/.config",
   "XDG_RUNTIME_DIR": f"{job}/run", "LANG": "C.UTF-8", "PATH": "/app/bin"},
)
