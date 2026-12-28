#!/usr/bin/env python3
"""Installs LibreSprite and the free art kits under /data/libresprite. `check` exits 0 when ready."""
import hashlib, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

HOME = Path("/data/libresprite")
JAIL = HOME / "jail"
VERSION = "1.3"
URL = f"https://github.com/LibreSprite/LibreSprite/releases/download/v{VERSION}/libresprite-v{VERSION}-linux-x86_64.AppImage"
SHA256 = "fd90bddda8135fe00f4a9a9c8c9ebd48f9b07e8782ab269be5c9efb1a851af30"
MARK = JAIL / "app" / ".version"
# Free kits (MIT), at fixed commits; Git checks that the content is exactly that.
KITS = {
  "forge": ("https://github.com/0x0funky/agent-sprite-forge", "6b4e565a14712af701d94acd13cdbbeb1633d14a", ("/skills/", "/LICENSE")),
  "pixelfx": ("https://github.com/patch-gg/pixelfx", "5294518ce7c72e48b6100a744596e0acf57f2826",
              ("/src/", "/tools/", "/package.json", "/LICENSE", "/NOTICE.md")),
}
INI = """[general]
screen_scale = 1
gpu_acceleration = false
left_tool_bar = true

[experimental]
ui_scale = 1

[FileSelect]
CurrentDirectory = /drawings
"""


def ready():
  return (MARK.exists() and MARK.read_text().strip() == VERSION
          and all((HOME / name / ".commit").exists() and (HOME / name / ".commit").read_text() == kit[1] for name, kit in KITS.items())
          and (JAIL / "drawings").is_dir())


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


def apply():
  for name in ("home", "tmp", "drawings", "share/libresprite"):
    (JAIL / name).mkdir(parents=True, exist_ok=True)
  (HOME / "run").mkdir(mode=0o700, exist_ok=True)
  (HOME / ".gitignore").write_text("/jail/app/\n/jail/home/\n/jail/tmp/\n/run/\n/forge/\n/pixelfx/\n/tmp*/\n")
  if not MARK.exists() or MARK.read_text().strip() != VERSION:
    install_program()
  for name, (url, commit, parts) in KITS.items():
    if not (HOME / name / ".commit").exists() or (HOME / name / ".commit").read_text() != commit:
      install_kit(name, url, commit, parts)
  link = JAIL / "share/libresprite/data"
  if not link.is_symlink():
    link.symlink_to("/app/bin/data")
  sudo("chown", "6100:1000", JAIL / "home", JAIL / "drawings", JAIL / "tmp")
  sudo("chmod", "2770", JAIL / "home", JAIL / "drawings", JAIL / "tmp")
  if subprocess.run(["sudo", "-n", "test", "-e", str(JAIL / "home/.config/libresprite/libresprite.ini")]).returncode:
    with tempfile.NamedTemporaryFile("w", suffix=".ini") as ini:
      ini.write(INI); ini.flush()
      sudo("install", "-d", "-o", "6100", "-g", "1000", "-m", "2770",
           JAIL / "home/.config", JAIL / "home/.config/libresprite")
      sudo("install", "-o", "6100", "-g", "1000", "-m", "660", ini.name,
           JAIL / "home/.config/libresprite/libresprite.ini")


if __name__ == "__main__":
  if sys.argv[1:] == ["check"]:
    sys.exit(0 if ready() else 1)
  if sys.argv[1:] == ["apply"]:
    apply()
    sys.exit(0 if ready() else 1)
  sys.exit("usage: setup.py check|apply")
