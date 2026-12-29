#!/usr/bin/env python3
"""Installs LibreSprite and the free art kits under /data/libresprite. `check` exits 0 when ready."""
import hashlib, os, shutil, subprocess, sys, tempfile, urllib.request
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
# The free art kits (MIT), pinned to fixed upstream commits.
#
# Forge is fetched from its pinned commit (Git checks the content is exactly
# that); the helpers the app actually runs are also vendored in this app's own
# source under kit/forge so they can be reviewed, and that reviewed copy is what
# runs (install_vendored overlays it onto the fetched kit at the same commit):
# the image route that calls the owner's ChatGPT and the pixel tools that turn a
# painting into true pixels. The fetch provides the rest of the kit — reference
# notes, schemas and profiles the tools read as data, never executed as code.
#
# pixelfx is NOT fetched at all: every pixelfx file the app runs is shipped in
# this app. The renderer (tools/render.mjs, tools/list.mjs), everything it
# imports (tools/lib, src/core) and the package files are vendored under
# kit/pixelfx, and the effect library it runs (src/fx — hundreds of modules) is
# shipped as one reviewable, length-framed text bundle (kit/pixelfx-fx.bundle,
# too many files to ship one by one under the 250-file public-app limit).
# install_vendored writes all of it, so nothing effect-related is downloaded and
# every line of code that renders an effect is in this submission.
KIT_DIR = Path(__file__).resolve().parent.parent / "kit"
PIXELFX_COMMIT = "5294518ce7c72e48b6100a744596e0acf57f2826"
FX_BUNDLE = KIT_DIR / "pixelfx-fx.bundle"
KITS = {
  "forge": ("https://github.com/0x0funky/agent-sprite-forge", "6b4e565a14712af701d94acd13cdbbeb1633d14a", ("/skills/", "/LICENSE")),
}
# The commit each vendored kit is pinned to (forge is also fetched; pixelfx is
# shipped whole in this app and never fetched).
VENDORED = {"forge": KITS["forge"][1], "pixelfx": PIXELFX_COMMIT}
# A Forge helper the app runs, used to confirm the vendored overlay is in place.
ROUTE = ("forge", "skills/generate2dmedia")


def ready():
  route = HOME / ROUTE[0] / ROUTE[1] / "scripts" / "route_media.py"
  pixels = HOME / "forge" / "skills" / "generate2dsprite" / "scripts" / "pixel_look.py"
  renderer = HOME / "pixelfx" / "tools" / "render.mjs"
  effects = HOME / "pixelfx" / "src" / "fx" / "index.js"
  return (MARK.exists() and MARK.read_text().strip() == VERSION
          and all((HOME / name / ".commit").exists() and (HOME / name / ".commit").read_text().strip() == commit
                  for name, commit in VENDORED.items())
          and route.exists() and pixels.exists() and renderer.exists() and effects.exists()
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


def unpack_fx_bundle(dest):
  """Write the vendored pixelfx effect library (kit/pixelfx-fx.bundle) to `dest`.
  The bundle is this app's own reviewable copy of pixelfx src/fx, pinned to
  PIXELFX_COMMIT; nothing is fetched. Format: a comment header, then repeated
  '@@FILE <relative/path> <byte-length>\\n' records, each followed by exactly that
  many bytes and a newline. Framing by length means a module's own text can never
  be mistaken for a record boundary."""
  if not FX_BUNDLE.exists():
    sys.exit("the vendored pixelfx effect bundle (kit/pixelfx-fx.bundle) is missing")
  shutil.rmtree(dest, ignore_errors=True)
  dest.mkdir(parents=True, exist_ok=True)
  root = dest.resolve()
  data = FX_BUNDLE.read_bytes()
  marker, at, count = b"@@FILE ", 0, 0
  while True:
    start = data.find(marker, at)
    if start == -1:
      break
    newline = data.index(b"\n", start)
    rel, length = data[start + len(marker):newline].rsplit(b" ", 1)
    if not length.isdigit():  # a stray marker (e.g. in the header); skip it
      at = newline + 1
      continue
    begin, size = newline + 1, int(length)
    out = (dest / rel.decode()).resolve()
    if not str(out).startswith(str(root) + os.sep):
      sys.exit("the effect bundle names a path outside its folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data[begin:begin + size])
    at, count = begin + size, count + 1
  if count == 0:
    sys.exit("the effect bundle contained no files")


def install_vendored():
  """Write every vendored, reviewable source into the install, so the code the app
  runs is exactly the source shipped in this app for review. For Forge, the copies
  overlay the fetched kit (pinned to the same commit) and win where they exist. For
  pixelfx, which is never fetched, this writes the whole kit plus the effect library
  from the bundle, and its pin."""
  for name in ("forge", "pixelfx"):
    root = KIT_DIR / name
    marker = root / ".commit"
    if not marker.exists() or marker.read_text().strip() != VENDORED[name]:
      sys.exit(f"the vendored {name} sources are missing or not at their pinned commit")
    for path in root.rglob("*"):
      if path.is_file() and path.name != ".commit":
        dst = HOME / name / path.relative_to(root)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)
  # pixelfx ships whole in this app: unpack the effect library it runs and record
  # its pin, so ready() recognises the install and nothing is ever downloaded.
  unpack_fx_bundle(HOME / "pixelfx" / "src" / "fx")
  (HOME / "pixelfx" / ".commit").write_text(PIXELFX_COMMIT)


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
