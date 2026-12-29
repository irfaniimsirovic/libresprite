#!/usr/bin/env python3
"""Installs LibreSprite and the free art kits under /data/libresprite. `check` exits 0 when ready."""
import hashlib, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

HOME = Path("/data/libresprite")
JAIL = HOME / "jail"
APP = JAIL / "app"
# LibreSprite finds its read-only program data (gui.xml, themes) next to the
# binary, through this link; it runs unprivileged, so nothing here needs root.
DATA_LINK = APP / "shared" / "lib" / "data"
VERSION = "1.3"
URL = f"https://github.com/LibreSprite/LibreSprite/releases/download/v{VERSION}/libresprite-v{VERSION}-linux-x86_64.AppImage"
SHA256 = "fd90bddda8135fe00f4a9a9c8c9ebd48f9b07e8782ab269be5c9efb1a851af30"
MARK = JAIL / "app" / ".version"
# The free art kits (MIT), installed from their fixed upstream commits; Git checks
# that the content is exactly that. Every helper the app actually runs is also
# vendored in this app's own source under kit/ so it can be reviewed, and that
# reviewed copy is what runs (install_vendored overlays it onto the fetched kit at
# the same pinned commit): for Forge, the image route that calls the owner's
# ChatGPT and the pixel tools that turn a painting into true pixels; for pixelfx,
# the renderer the app runs (tools/render.mjs and tools/list.mjs) and everything
# it imports (tools/lib and src/core). Only pixelfx's effect library itself — its
# hundreds of ready effect files, read as data at render time — stays fetched at
# its pinned commit, being too large for the 250-file public-app limit.
KIT_DIR = Path(__file__).resolve().parent.parent / "kit"
KITS = {
  "forge": ("https://github.com/0x0funky/agent-sprite-forge", "6b4e565a14712af701d94acd13cdbbeb1633d14a", ("/skills/", "/LICENSE")),
  "pixelfx": ("https://github.com/patch-gg/pixelfx", "5294518ce7c72e48b6100a744596e0acf57f2826",
              ("/src/", "/tools/", "/package.json", "/LICENSE", "/NOTICE.md")),
}
# A Forge helper the app runs, used to confirm the vendored overlay is in place.
ROUTE = ("forge", "skills/generate2dmedia")


def ready():
  route = HOME / ROUTE[0] / ROUTE[1] / "scripts" / "route_media.py"
  pixels = HOME / "forge" / "skills" / "generate2dsprite" / "scripts" / "pixel_look.py"
  renderer = HOME / "pixelfx" / "tools" / "render.mjs"
  return (MARK.exists() and MARK.read_text().strip() == VERSION
          and all((HOME / name / ".commit").exists() and (HOME / name / ".commit").read_text().strip() == kit[1]
                  for name, kit in KITS.items())
          and route.exists() and pixels.exists() and renderer.exists()
          and DATA_LINK.is_symlink() and (JAIL / "tmp").is_dir())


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


def install_vendored():
  """Overlay every vendored, reviewable source onto the fetched kit, so the helpers
  the app actually runs are exactly the sources shipped in this app for review. The
  fetch provides the rest of the kit (data the running tools read); the vendored
  copies, pinned to the same commit, win where they exist."""
  for name in ("forge", "pixelfx"):
    root = KIT_DIR / name
    marker = root / ".commit"
    if not marker.exists() or marker.read_text().strip() != KITS[name][1]:
      sys.exit(f"the vendored {name} sources are missing or not at their pinned commit")
    for path in root.rglob("*"):
      if path.is_file() and path.name != ".commit":
        dst = HOME / name / path.relative_to(root)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)


def apply():
  # Just a scratch parent for each run's own private folder (server/studio.py).
  (JAIL / "tmp").mkdir(parents=True, exist_ok=True)
  (HOME / "run").mkdir(mode=0o700, exist_ok=True)
  # Kept empty on purpose: the painting route's config lookup points here and finds
  # no separate Forge provider settings (server/paint.py NO_FORGE_CONFIG).
  (HOME / "forge-config").mkdir(exist_ok=True)
  (HOME / ".gitignore").write_text("/jail/app/\n/jail/tmp/\n/run/\n/forge/\n/pixelfx/\n/forge-config/\n/tmp*/\n")
  if not MARK.exists() or MARK.read_text().strip() != VERSION:
    install_program()
  for name, (url, commit, parts) in KITS.items():
    if not (HOME / name / ".commit").exists() or (HOME / name / ".commit").read_text().strip() != commit:
      install_kit(name, url, commit, parts)
  install_vendored()  # always: the reviewed helper sources are what run
  # LibreSprite looks for its program data next to the binary; link it there.
  # Everything runs as this unprivileged app user, so no chown or sudo is needed.
  if not DATA_LINK.is_symlink():
    DATA_LINK.unlink(missing_ok=True)
    DATA_LINK.symlink_to(APP / "bin" / "data")


if __name__ == "__main__":
  if sys.argv[1:] == ["check"]:
    sys.exit(0 if ready() else 1)
  if sys.argv[1:] == ["apply"]:
    apply()
    sys.exit(0 if ready() else 1)
  sys.exit("usage: setup.py check|apply")
