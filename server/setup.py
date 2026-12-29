#!/usr/bin/env python3
"""Installs LibreSprite and the free art kits under /data/libresprite. `check` exits 0 when ready."""
import hashlib, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

HOME = Path("/data/libresprite")
JAIL = HOME / "jail"
# A restricted Codex home for painting: only the sign-in token is reachable here
# (a link to it), never the shared /data/cli-auth/codex tree with every chat's
# sessions, memories and generated images. The image generator writes its own
# output under this folder, so the app never touches the shared directory.
CODEX_HOME = HOME / "codex-home"
SHARED_CODEX_AUTH = Path("/data/cli-auth/codex/auth.json")
VERSION = "1.3"
URL = f"https://github.com/LibreSprite/LibreSprite/releases/download/v{VERSION}/libresprite-v{VERSION}-linux-x86_64.AppImage"
SHA256 = "fd90bddda8135fe00f4a9a9c8c9ebd48f9b07e8782ab269be5c9efb1a851af30"
MARK = JAIL / "app" / ".version"
# The free art kits (MIT), installed from their fixed upstream commits; Git checks
# that the content is exactly that. The image route — route_media and cli_media,
# which build and restrict the call to the owner's ChatGPT — is instead vendored
# in this app's own source under kit/ (see ROUTE) so it can be reviewed, and that
# reviewed copy is what runs (install_route overlays it onto the fetched kit).
KIT_DIR = Path(__file__).resolve().parent.parent / "kit"
KITS = {
  "forge": ("https://github.com/0x0funky/agent-sprite-forge", "6b4e565a14712af701d94acd13cdbbeb1633d14a", ("/skills/", "/LICENSE")),
  "pixelfx": ("https://github.com/patch-gg/pixelfx", "5294518ce7c72e48b6100a744596e0acf57f2826",
              ("/src/", "/tools/", "/package.json", "/LICENSE", "/NOTICE.md")),
}
ROUTE = ("forge", "skills/generate2dmedia")  # vendored image route, overlaid onto the fetched kit


def ready():
  route = HOME / ROUTE[0] / ROUTE[1] / "scripts" / "route_media.py"
  return (MARK.exists() and MARK.read_text().strip() == VERSION
          and all((HOME / name / ".commit").exists() and (HOME / name / ".commit").read_text().strip() == kit[1]
                  for name, kit in KITS.items())
          and route.exists() and (JAIL / "drawings").is_dir())


def sudo(*args):
  subprocess.run(["sudo", "-n", *map(str, args)], check=True)


def install_program():
  with tempfile.TemporaryDirectory(dir=HOME) as tmp:
    image = Path(tmp) / "libresprite.AppImage"
    with urllib.request.urlopen(URL, timeout=120) as src, open(image, "wb") as out:
      shutil.copyfileobj(src, out)
    if hashlib.sha256(image.read_bytes()).hexdigest() != SHA256:
      sys.exit("LibreSprite download did not match its published checksum")
    image.chmod(0o755)
    subprocess.run([str(image), "--appimage-extract"], cwd=tmp, check=True, stdout=subprocess.DEVNULL)
    app = Path(tmp) / "squashfs-root"
    # Only the GPU path needs these (180 MB); it is off in the default settings.
    for pattern in ("libLLVM*", "libgallium*"):
      for lib in (app / "shared/lib").glob(pattern):
        lib.unlink()
    subprocess.run(["chmod", "-R", "a+rX", str(app)], check=True)
    (app / ".version").write_text(VERSION)
    if (JAIL / "app").exists():
      shutil.rmtree(JAIL / "app")
    app.rename(JAIL / "app")


def install_kit(name, url, commit, parts):
  with tempfile.TemporaryDirectory(dir=HOME) as tmp:
    def git(*args):
      subprocess.run(["git", "-C", tmp, "-c", "core.hooksPath=/dev/null", *args], check=True, stdout=subprocess.DEVNULL, timeout=300)
    git("init", "-q")
    git("remote", "add", "origin", url)
    git("sparse-checkout", "set", "--no-cone", *parts)
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit)
    git("checkout", "-q", commit)
    shutil.rmtree(Path(tmp) / ".git")
    (Path(tmp) / ".commit").write_text(commit)
    shutil.rmtree(HOME / name, ignore_errors=True)
    shutil.copytree(tmp, HOME / name)


def install_route():
  """Overlay the vendored, reviewable image route onto the fetched kit, so the
  code that calls the owner's ChatGPT is exactly the source shipped for review."""
  name, rel = ROUTE
  commit = KITS[name][1]
  marker = KIT_DIR / name / ".commit"
  if not marker.exists() or marker.read_text().strip() != commit:
    sys.exit("the vendored image route is missing or not at its pinned commit")
  dst = HOME / name / rel
  shutil.rmtree(dst, ignore_errors=True)
  shutil.copytree(KIT_DIR / name / rel, dst)


def apply():
  for name in ("home", "tmp", "drawings", "share/libresprite"):
    (JAIL / name).mkdir(parents=True, exist_ok=True)
  (HOME / "run").mkdir(mode=0o700, exist_ok=True)
  # The restricted painting home: readable only by the app's own user, with just
  # a link to the sign-in token — no copy of it, and none of the shared tree.
  CODEX_HOME.mkdir(mode=0o700, exist_ok=True)
  CODEX_HOME.chmod(0o700)
  auth = CODEX_HOME / "auth.json"
  if not auth.is_symlink():
    auth.unlink(missing_ok=True)
    auth.symlink_to(SHARED_CODEX_AUTH)
  (HOME / ".gitignore").write_text("/jail/app/\n/jail/home/\n/jail/tmp/\n/run/\n/forge/\n/pixelfx/\n/codex-home/\n/tmp*/\n")
  if not MARK.exists() or MARK.read_text().strip() != VERSION:
    install_program()
  for name, (url, commit, parts) in KITS.items():
    if not (HOME / name / ".commit").exists() or (HOME / name / ".commit").read_text().strip() != commit:
      install_kit(name, url, commit, parts)
  install_route()  # always: the reviewed image route is what runs
  link = JAIL / "share/libresprite/data"
  if not link.is_symlink():
    link.symlink_to("/app/bin/data")
  # Each job runs as an unprivileged user in this app's group and brings its own
  # home and runtime dir (server/studio.py), so these parents only need to be
  # setgid and group-shared: the job folders made inside tmp inherit the group,
  # results are readable here, and no file is ever chowned to root.
  sudo("chmod", "2770", JAIL / "home", JAIL / "drawings", JAIL / "tmp")


if __name__ == "__main__":
  if sys.argv[1:] == ["check"]:
    sys.exit(0 if ready() else 1)
  if sys.argv[1:] == ["apply"]:
    apply()
    sys.exit(0 if ready() else 1)
  sys.exit("usage: setup.py check|apply")
