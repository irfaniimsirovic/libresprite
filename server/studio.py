"""Artworks made by agents: drawing them inside LibreSprite and exporting them.

APP_STORAGE_DIR/art/<id>/ holds meta.json, chat (the artist's chat id), stage
(what is being painted now), art.ase (the drawing), big.png or big.gif (what
the gallery shows), clip-<name>.gif, strip.png (every frame in a row),
sheet.png + sheet.json (one row a clip, for game engines), pack.zip and
preview.png (what the agent looks at).
"""
import base64, contextlib, fcntl, hashlib, io, json, os, re, secrets, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request, zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

import ase

HERE = Path(__file__).resolve().parent
JAIL = Path("/data/libresprite/jail")
APP = JAIL / "app"
LOADER = APP / "shared" / "lib" / "ld-linux-x86-64.so.2"
LIBPATH = f"{APP}/shared/lib:{APP}/shared/lib/gbm:{APP}/shared/lib/pulseaudio"
BINARY = APP / "shared" / "bin" / "libresprite"
WORK = JAIL / "tmp"
ART = Path(os.environ["APP_STORAGE_DIR"]) / "art"
RUN_SECONDS = 40
SIZES = range(8, 257)
MAX_FRAMES = 48
MAX_LAYERS = 12
NOISE = re.compile(r"^(Loading file|Using loader|Reading file|Invalid default|EasyTab|Tablet support|@@drawn|\s*$)")
INI = """[general]
screen_scale = 1
gpu_acceleration = false
left_tool_bar = true

[experimental]
ui_scale = 1
"""
TAKES = ("Take the most natural reading of the idea and make it excellent.",
         "Make this one bolder: a stronger pose, angle or composition than the obvious one.",
         "Make this one surprising: an unusual palette, light or mood that still fits the idea.")


class Problem(Exception):
  pass


def libresprite(job, *args):
  """Run LibreSprite headless as this unprivileged app user — no sudo, no root,
  no chroot. `job` is this run's own folder, used as its working directory, home
  and runtime dir. Batch mode (`-b`) opens no display. `timeout` guards against a
  script that never returns; it runs as the same user, so no privilege is needed
  to signal the program. LibreSprite finds its read-only program data through the
  `shared/lib/data` link beside the binary (server/setup.py)."""
  began = time.monotonic()
  env = {
    "HOME": str(job / "home"), "XDG_CONFIG_HOME": str(job / "home" / ".config"),
    "XDG_RUNTIME_DIR": str(job / "run"), "LANG": "C.UTF-8", "NO_COLOR": "1",
    "PATH": f"{APP}/bin:/usr/bin:/bin",
  }
  done = subprocess.run(
    ["timeout", "-k", "2", str(RUN_SECONDS),
     str(LOADER), "--library-path", LIBPATH, str(BINARY), "-b", *map(str, args)],
    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
    cwd=str(job), env=env,
  )
  if done.returncode and time.monotonic() - began >= RUN_SECONDS:
    raise Problem(f"The script ran longer than {RUN_SECONDS} seconds. Look for an endless loop.")
  return done.stdout


_NODE = None


def node_permission():
  """Node and the flag that turns on its permission model, found once. The agent's
  drawing script runs under this model as a first, in-runtime layer that keeps it
  to the one job folder. The real boundary is the kernel's, installed by
  server/sandbox.py before Node starts: Landlock confines every write to the job
  folder and allows reads only of the system files Node needs to run (never the
  owner's data or other artwork), and a seccomp filter takes the network away (no
  socket of any kind). So the script runs in a real OS-isolated worker that can
  reach nothing but its own job, with no network."""
  global _NODE
  if _NODE is None:
    node = shutil.which("node")
    if not node:
      raise Problem("The drawing tool needs Node, which is not installed. Tell the owner.")
    for flag in ("--permission", "--experimental-permission"):
      probe = subprocess.run([node, flag, "-e", "0"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
      if probe.returncode == 0:
        _NODE = (node, flag)
        break
    else:
      raise Problem("This Node is too old to sandbox a drawing script (needs the permission model). Tell the owner.")
  return _NODE


def node_draw(job, script, shape, init_cels, colors):
  """Run one drawing script in an OS-isolated Node worker, feeding it this job's
  own pixels and reading the changed pixels back. server/sandbox.py installs a
  kernel filesystem boundary (Landlock, writes confined to `job`, no reach into
  the owner's data) and a seccomp network block, then execs Node under its
  permission model, so the script is confined to `job` with no network.
  LibreSprite is never given the script. Returns the changed cels and what the
  script printed."""
  node, flag = node_permission()
  payload = {
    "width": shape["width"], "height": shape["height"], "frames": len(shape["durations"]),
    "layers": shape["layers"], "palette": colors,
    "cels": {f"{layer}:{frame}": base64.b64encode(bytes(data)).decode()
             for (layer, frame), data in init_cels.items()},
  }
  (job / "in.json").write_text(json.dumps(payload))
  before, after = (HERE / "draw.js").read_text().split("//__SCRIPT__")
  (job / "draw.js").write_text(before + "\n" + script + "\n" + after)
  began = time.monotonic()
  done = subprocess.run(
    ["timeout", "-k", "2", str(RUN_SECONDS), sys.executable, str(HERE / "sandbox.py"), str(job), node, flag,
     f"--allow-fs-read={job}", f"--allow-fs-write={job}",
     str(job / "draw.js"), str(job / "in.json"), str(job / "out.json")],
    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
    cwd=str(job), env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(job), "NO_COLOR": "1"},
  )
  log = done.stdout
  printed = "\n".join(line for line in log.splitlines() if line.strip() and line.strip() != "@@drawn")
  if "@@drawn" not in log or not (job / "out.json").exists():
    if done.returncode and time.monotonic() - began >= RUN_SECONDS:
      raise Problem(f"The script ran longer than {RUN_SECONDS} seconds. Look for an endless loop.")
    first = before.count("\n") + 1
    printed = re.sub(r"draw\.js:(\d+)", lambda m: f"your script, line {int(m[1]) - first}", printed).replace(str(job) + "/", "")
    raise Problem(f"The script stopped before it finished; the artwork is unchanged.\n{printed[:2000]}")
  cels = {}
  for key, encoded in json.loads((job / "out.json").read_text()).items():
    layer, frame = (int(part) for part in key.split(":"))
    cels[layer, frame] = bytearray(base64.b64decode(encoded))
  return cels, printed


@contextlib.contextmanager
def workspace():
  """One private folder per run, owned by this app user, with this run's own
  LibreSprite home and runtime dir. Nothing here is shared with another run.
  LibreSprite finds its read-only program data (gui.xml, themes) through the
  `shared/lib/data` link set up beside the binary (server/setup.py), not from
  this folder."""
  WORK.mkdir(parents=True, exist_ok=True)
  path = Path(tempfile.mkdtemp(dir=WORK, prefix="art-"))
  config = path / "home" / ".config" / "libresprite"
  config.mkdir(parents=True)
  (path / "run").mkdir(mode=0o700)
  (config / "libresprite.ini").write_text(INI)
  try:
    yield path
  finally:
    shutil.rmtree(path, ignore_errors=True)


@contextlib.contextmanager
def locked(art_id, wait=True):
  if not re.fullmatch(r"[a-f0-9]{10}", art_id or "") or not (ART / art_id).is_dir():
    raise Problem("There is no artwork with that id.")
  with open(ART / art_id / ".lock", "w") as lock:
    try:
      fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError as error:
      raise Problem("An artist is working on this one. Try again when it is finished.") from error
    yield ART / art_id


ARTISTS = Path(os.environ["APP_STORAGE_DIR"]) / "artists"


def _artist_key(chat_id):
  return hashlib.sha256(chat_id.encode()).hexdigest()


def bind_artist(folder, chat_id):
  """Record, before the artist's first turn, that this chat paints this one
  artwork (server/studio.py create sends the opening turn only after this).

  The chat id also joins an append-only registry that outlives the artwork, so a
  chat this app started as an artist stays known to be an artist even after its
  piece is deleted. The registry is written first: if anything fails afterwards
  the chat is still recognised as an artist, never mistaken for the owner."""
  ARTISTS.mkdir(parents=True, exist_ok=True)
  (ARTISTS / _artist_key(chat_id)).write_text("")
  (folder / "chat").write_text(chat_id)


def is_known_artist(chat_id):
  """Whether this chat is one the app started as an artist (registry above)."""
  return isinstance(chat_id, str) and bool(chat_id) and (ARTISTS / _artist_key(chat_id)).exists()


def bound_artwork(caller_chat):
  """The one artwork this caller's artist chat was started for, if any.

  Each artwork records the chat of the artist that paints it (bind_artist). An
  artist therefore works only on its own piece: the server reads the artwork from
  the caller, never from an id the tool call supplies, so a confused or steered
  artist cannot reach into another artwork."""
  if not isinstance(caller_chat, str) or not caller_chat:
    return None
  for folder in ART.iterdir() if ART.is_dir() else ():
    with contextlib.suppress(OSError):
      if (folder / "meta.json").exists() and (folder / "chat").read_text().strip() == caller_chat:
        return folder.name
  return None


def _target(args, caller_chat):
  """The artwork a draw/paint tool call acts on.

  An artist is pinned to its own piece and can reach no other. Only the owner's
  own agent — a caller this app never started as an artist — may name one with
  art_id. An artist whose identity does not match a current artwork (its piece
  was deleted, or a stray call) is refused outright, never treated as the owner,
  so it cannot borrow the owner's reach into other artwork."""
  bound = bound_artwork(caller_chat)
  if bound is not None:
    if args.get("art_id") and args["art_id"] != bound:
      raise Problem("This artist works only on its own artwork; leave out art_id.")
    return bound
  if is_known_artist(caller_chat):
    raise Problem("This artist has no artwork to work on.")
  return args.get("art_id")


def would_replace(folder, fresh):
  """Whether starting `fresh` work would throw away a finished piece."""
  return fresh and (folder / "art.ase").exists()


def allow_fresh_over_finished(folder, fresh, caller_chat, what):
  """Guard a fresh make or blank draw that would throw away a finished piece.

  Returns quietly when the work may go ahead. Otherwise it records a request on
  the artwork and raises, so the agent stops. Permission to replace finished art
  is a one-shot flag only the OWNER can set, in the app (service route
  art/<id>/replace, from the confirmation on the artwork's page); an agent cannot
  set it from its tool call, so no artist can throw away finished art on its own."""
  if not would_replace(folder, fresh):
    return
  meta = load(folder)
  if meta.pop("replace_ok", None):  # the owner confirmed in the app; use it once
    meta.pop("pending_replace", None)
    store(folder, meta)
    return
  meta["pending_replace"] = {"ts": time.time(), "chat": caller_chat or "", "what": str(what or "")[:200]}
  store(folder, meta)
  raise Problem(
    "This artwork already has a finished piece, and starting over would throw it "
    "away. Only the owner can allow that, and they do it in the app: they have "
    "been asked to confirm on this artwork's page. Stop here. If they allow it "
    "you will get a message to go on; otherwise keep the finished art and adjust "
    "it with change, view, move, mend or breathe (or draw with start_from "
    "\"current\") instead.")


def confirm_replace(art_id, ok):
  """The owner's answer, from the app, to a pending request to start a piece over.
  `ok` true arms the one-shot replace flag the next fresh make will consume; false
  clears the request and any standing permission."""
  with locked(art_id) as folder:
    meta = load(folder)
    meta.pop("pending_replace", None)
    if ok:
      meta["replace_ok"] = True
    else:
      meta.pop("replace_ok", None)
    store(folder, meta)
  return {"ok": bool(ok)}


def load(folder):
  return json.loads((folder / "meta.json").read_text())


def store(folder, meta):
  draft = folder / f".meta-{secrets.token_hex(4)}"
  draft.write_text(json.dumps(meta))
  os.replace(draft, folder / "meta.json")


def new_artwork(title, prompt, kind):
  art_id = secrets.token_hex(5)
  (ART / art_id).mkdir(parents=True)
  meta = {"id": art_id, "title": title[:80], "prompt": prompt, "kind": kind,
          "created": time.time(), "updated": time.time(), "version": 0}
  store(ART / art_id, meta)
  return meta


def slug(title):
  return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-") or "artwork"


# --- drawing -----------------------------------------------------------------

def _number(value, name, allowed):
  if isinstance(value, bool) or not isinstance(value, int) or value not in allowed:
    raise Problem(f"{name} must be a whole number from {allowed[0]} to {allowed[-1]}.")
  return value


def _color(value):
  match = re.fullmatch(r"#?([0-9a-fA-F]{6})", value if isinstance(value, str) else "")
  if not match:
    raise Problem(f"Palette colours look like #a1b2c3, not {value!r}.")
  return (*bytes.fromhex(match[1]), 255)


def _blank_sheet(args):
  width, height = (_number(args.get(name), name, SIZES) for name in ("width", "height"))
  times = args.get("frame_ms", 100)
  if isinstance(times, list):
    count = len(times)
  else:
    count, times = args.get("frames", 1), [times] * _number(args.get("frames", 1), "frames", range(1, MAX_FRAMES + 1))
  _number(count, "The number of frames", range(1, MAX_FRAMES + 1))
  for value in times:
    _number(value, "frame_ms", range(20, 5001))
  layers = args.get("layers") or ["art"]
  if not isinstance(layers, list) or len(layers) > MAX_LAYERS or not all(isinstance(n, str) and 0 < len(n) <= 40 for n in layers):
    raise Problem(f"layers must be 1 to {MAX_LAYERS} short names, bottom first.")
  tags = [(str(t["name"])[:40], _number(t.get("from"), "tag from", range(count)), _number(t.get("to"), "tag to", range(count)), 0)
          for t in args.get("tags") or [] if isinstance(t, dict) and t.get("name")]
  palette = [_color(c) for c in (args.get("palette") or [])][:256]
  shape = {"width": width, "height": height, "durations": times, "layers": layers, "tags": tags}
  return shape, palette


def _measure(frames):
  """Facts an eye can miss: size used, colours, how much each frame changes."""
  width, height = frames[0].size
  first = frames[0].getchannel("A").getbbox()
  colors = {c for f in frames for n, c in (f.getcolors(width * height) or []) if c[3]}
  facts = {"colours": len(colors), "painted_area_first_frame": list(first) if first else None}
  if len(frames) > 1:
    def changed(a, b):
      bands = ImageChops.difference(a, b).split()
      return width * height - ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), ImageChops.lighter(bands[2], bands[3])).histogram()[0]
    facts["pixels_changed_to_next_frame"] = [changed(frame, frames[(i + 1) % len(frames)]) for i, frame in enumerate(frames)]
    facts["note"] = "The last number is the jump from the last frame back to the first."
  return facts


def _preview(frames, target, names=None):
  """Frames, enlarged and numbered on a checkerboard, plus actual size."""
  width, height = frames[0].size
  columns = 1 if len(frames) == 1 else min(len(frames), max(2, min(6, 1500 // (max(width, 24) * 2))))
  rows = -(-len(frames) // columns)
  zoom = max(1, min(1500 // (columns * (width + 2)), 1500 // (rows * (height + 6)), 24))
  cell_w, cell_h = width * zoom + 12, height * zoom + 26
  board = Image.new("RGB", (columns * cell_w, rows * cell_h + height + 12), (28, 28, 32))
  draw = ImageDraw.Draw(board)
  step = max(4, zoom * 4)
  for index, frame in enumerate(frames):
    x, y = (index % columns) * cell_w + 6, (index // columns) * cell_h + 20
    for j in range(0, height * zoom, step):
      for i in range(0, width * zoom, step):
        shade = 118 if (i // step + j // step) % 2 else 142
        draw.rectangle((x + i, y + j, min(x + i + step, x + width * zoom) - 1, min(y + j + step, y + height * zoom) - 1), (shade,) * 3)
    big = frame.resize((width * zoom, height * zoom), Image.NEAREST)
    board.paste(big, (x, y), big)
    draw.text((x, y - 16), names[index] if names else f"{index}" if len(frames) > 1 else f"{width}x{height}, {zoom}x", (220, 220, 225))
  board.paste(frames[0], (6, rows * cell_h + 6), frames[0])
  board.save(target)


def _gif(frames, times, zoom, target):
  """A looping GIF with exact colours where 255 are enough."""
  colors = sorted({c[:3] for f in frames for _, c in f.getcolors(f.width * f.height) if c[3] > 127})
  strip = Image.new("RGB", (frames[0].width, frames[0].height * len(frames)))
  for i, frame in enumerate(frames):
    strip.paste(frame.convert("RGB"), (0, i * frame.height))
  if 0 < len(colors) <= 255:
    table = Image.new("P", (1, 1))
    table.putpalette([v for c in colors for v in c] + list(colors[0]) * (256 - len(colors)))
    flat = strip.quantize(palette=table, dither=Image.Dither.NONE)
  else:
    flat = strip.quantize(255, dither=Image.Dither.NONE)
  pages = []
  for i, frame in enumerate(frames):
    page = flat.crop((0, i * frame.height, frame.width, (i + 1) * frame.height))
    page.paste(255, mask=frame.getchannel("A").point(lambda a: 0 if a > 127 else 255))
    pages.append(page.resize((frame.width * zoom, frame.height * zoom), Image.NEAREST))
  pages[0].save(target, save_all=True, append_images=pages[1:], duration=times, loop=0, disposal=2, transparency=255, optimize=False)


def _sheet(frames, clips, times, target):
  """One row a clip (long clips wrap), with the JSON game engines read. Phaser finds frames by the names "0", "1", ..."""
  width, height = frames[0].size
  most = max(1, 2048 // width)
  places, row = {}, 0
  for clip in clips:
    for i, frame in enumerate(range(clip["from"], clip["to"] + 1)):
      places[frame] = (i % most, row + i // most)
    row += -(-(clip["to"] - clip["from"] + 1) // most)
  columns = max(x for x, _ in places.values()) + 1
  sheet = Image.new("RGBA", (columns * width, row * height))
  listed = []
  for frame, (x, y) in sorted(places.items()):
    sheet.paste(frames[frame], (x * width, y * height))
    listed.append({"filename": str(len(listed)), "frame": {"x": x * width, "y": y * height, "w": width, "h": height}, "rotated": False,
                   "trimmed": False, "spriteSourceSize": {"x": 0, "y": 0, "w": width, "h": height}, "sourceSize": {"w": width, "h": height},
                   "duration": times[frame]})
  sheet.save(target / "sheet.png")
  order = [f for f, _ in sorted(places.items())]
  (target / "sheet.json").write_text(json.dumps({"frames": listed, "meta": {
    "app": "Libre Art", "image": "sheet.png", "format": "RGBA8888", "size": {"w": sheet.width, "h": sheet.height}, "scale": "1",
    "frameTags": [{"name": c["name"], "from": order.index(c["from"]), "to": order.index(c["to"]), "direction": "forward"} for c in clips]}}, indent=1))


def _pack(here, target, title, frames, clips, layers):
  with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as pack:
    def image(name, picture):
      data = io.BytesIO()
      picture.save(data, "PNG")
      pack.writestr(name, data.getvalue())
    pack.write(here / "art.ase", f"{title}.ase")
    for name in ("sheet.png", "sheet.json"):
      pack.write(here / name, name)
    if (here / "CREDITS.txt").exists():
      pack.write(here / "CREDITS.txt", "CREDITS.txt")
    for clip in clips:
      count = clip["to"] - clip["from"] + 1
      for i in range(count):
        image(f"frames/{clip['name']}.png" if count == 1 else f"frames/{clip['name']}/{i:02d}.png", frames[clip["from"] + i])
      if count > 1:
        pack.write(here / clip["file"], f"gifs/{clip['name']}.gif")
    for i, (name, picture) in enumerate(layers):
      image(f"layers/{i + 1}-{slug(name)}.png", picture)


def _clips(tags, count, loops):
  """The tagged frame ranges, and what no tag names."""
  clips, at = [], 0
  for name, first, last, _ in sorted(tags, key=lambda t: t[1]):
    if first < at or last >= count:
      continue
    if first > at:
      clips.append({"name": f"part{len(clips) + 1}", "from": at, "to": first - 1})
    clips.append({"name": slug(name).replace("-", "_") if name else f"part{len(clips) + 1}", "from": first, "to": last})
    at = last + 1
  if at < count:
    clips.append({"name": "all" if not clips else f"part{len(clips) + 1}", "from": at, "to": count - 1})
  used = set()
  for clip in clips:
    while clip["name"] in used:
      clip["name"] += "_2"
    used.add(clip["name"])
    clip["file"] = f"clip-{clip['name']}.gif" if clip["to"] > clip["from"] else None
    clip["loop"] = bool(loops.get(clip["name"], True))
  return clips


def _export(source, folder, meta, shape, focus=None):
  """Renders `source` (.ase) in LibreSprite and makes it the artwork.

  `focus` names the clip that was just made: the preview and the gallery show it."""
  times, count = shape["durations"], len(shape["durations"])
  with workspace() as here:
    shutil.copyfile(source, here / "art.ase")
    log = libresprite(here, here / "art.ase", "--sheet", here / "strip.png", "--sheet-type", "horizontal")
    if not (here / "strip.png").exists():
      raise Problem("LibreSprite could not export the drawing. " + " ".join(l for l in log.splitlines() if not NOISE.match(l))[:400])
    strip = Image.open(here / "strip.png").convert("RGBA")
    frames = [strip.crop((i * shape["width"], 0, (i + 1) * shape["width"], shape["height"])) for i in range(count)]
    clips = _clips(shape.get("tags") or [], count, meta.get("loops", {}))
    moving = [c for c in clips if c["file"]]
    zoom = max(1, min(16, 768 // max(shape["width"], shape["height"])))
    for clip in moving:
      span = slice(clip["from"], clip["to"] + 1)
      _gif(frames[span], times[span], zoom, here / clip["file"])
    _sheet(frames, clips, times, here)
    shown = next((c for c in moving if c["name"] == focus), moving[0] if moving else None)
    if shown:
      kind = "gif"
      shutil.copyfile(here / shown["file"], here / "big.gif")
    else:
      kind = "png"
      flat = Image.open(here / "sheet.png")
      if meta["kind"] == "items":
        side = next(n for n in range(1, 99) if n * n >= count)
        flat = Image.new("RGBA", (side * shape["width"], -(-count // side) * shape["height"]))
        for i, frame in enumerate(frames):
          flat.paste(frame, (i % side * shape["width"], i // side * shape["height"]))
      elif count == 1 or meta["kind"] == "character":
        flat = frames[0]
      near = max(1, min(16, 1024 // max(flat.size)))
      flat.resize((flat.width * near, flat.height * near), Image.NEAREST).save(here / "big.png")
    layers = []
    if count == 1 and len(shape["layers"]) > 1:
      drawing = ase.read((here / "art.ase").read_bytes())
      layers = [(layer[0], Image.frombytes("RGBA", (shape["width"], shape["height"]), bytes(drawing["cels"][i, 0])))
                for i, layer in enumerate(drawing["layers"]) if (i, 0) in drawing["cels"]]
    for i, (_, picture) in enumerate(layers):
      picture.save(here / f"layer-{i}.png")
    if (folder / "CREDITS.txt").exists():
      shutil.copyfile(folder / "CREDITS.txt", here / "CREDITS.txt")
    _pack(here, here / "pack.zip", slug(meta["title"]), frames, clips, layers)
    looked = next((c for c in clips if c["name"] == focus), None)
    chosen = frames[looked["from"]:looked["to"] + 1] if looked else frames
    names = [c["name"] for c in clips] if meta["kind"] == "items" and len(clips) == count else None
    step = -(-len(chosen) // 24)
    _preview(chosen[::step], here / "preview.png", names if step == 1 else None)
    facts = _measure(chosen)
    made = ["art.ase", "strip.png", "sheet.png", "sheet.json", f"big.{kind}", "pack.zip", "preview.png",
            *(c["file"] for c in moving), *(f"layer-{i}.png" for i in range(len(layers)))]
    for name in made:
      shutil.copyfile(here / name, folder / f".new-{name}")
      os.replace(folder / f".new-{name}", folder / name)
    for old in [*folder.glob("clip-*.gif"), *folder.glob("layer-*.png")]:
      if old.name not in made:
        old.unlink()
  meta.update(format=kind, width=shape["width"], height=shape["height"], frames=count, layers=shape["layers"],
              clips=clips, shown=shown["name"] if shown else None, version=meta["version"] + 1, updated=time.time())
  store(folder, meta)
  return facts


def draw(args, caller_chat=None):
  """The agent tool: run one drawing script in LibreSprite and show the result.

  The artwork comes from the caller (an artist is pinned to its own piece), not
  from the tool call, so a steered artist cannot reach into another artwork."""
  script = args.get("script")
  if not isinstance(script, str) or not script.strip() or len(script) > 200_000:
    raise Problem("script must be JavaScript that draws with on(layer, frame).")
  art_id = _target(args, caller_chat)
  if art_id:
    return _draw(art_id, script, args, caller_chat)
  art_id = new_artwork(str(args.get("title") or "Untitled"), "", "picture")["id"]
  try:
    return _draw(art_id, script, args, caller_chat)
  except (Problem, ase.Unsupported):
    shutil.rmtree(ART / art_id, ignore_errors=True)
    raise


def _draw(art_id, script, args, caller_chat=None):
  with locked(art_id) as folder:
    meta = load(folder)
    if args.get("start_from") == "current":
      if not (folder / "art.ase").exists():
        raise Problem("Nothing has been drawn yet; leave out start_from.")
      drawing = ase.read((folder / "art.ase").read_bytes())
      shape = {"width": drawing["width"], "height": drawing["height"], "durations": drawing["durations"],
               "layers": [layer[0] for layer in drawing["layers"]], "tags": drawing["tags"]}
      layers, palette, start = drawing["layers"], drawing["palette"], drawing["cels"]
    else:
      allow_fresh_over_finished(folder, True, caller_chat, args.get("title") or "redraw from a blank canvas")
      shape, palette = _blank_sheet(args)
      layers, start = [(n, 3, 0, 255) for n in shape["layers"]], {}
    colors = args.get("palette") or []
    with workspace() as here:
      changed, said = node_draw(here, script, shape, start, colors)
      cels = {**start, **changed}
      (here / "out.ase").write_bytes(
        ase.write(shape["width"], shape["height"], layers, shape["durations"], shape["tags"], palette, cels=cels))
      if args.get("title"):
        meta["title"] = str(args["title"])[:80]
      facts = _export(here / "out.ase", folder, meta, shape)
  return {
    "art_id": art_id, "version": meta["version"], "size": [meta["width"], meta["height"]], "frames": meta["frames"],
    "layers": meta["layers"], **facts, "printed": said[:2000],
    "look_at": str(folder / "preview.png"),
    "next": "Open look_at with your image reader and judge it before you go on.",
  }


# --- gallery -----------------------------------------------------------------

def gallery():
  items = []
  for folder in ART.iterdir() if ART.is_dir() else ():
    if not (folder / "meta.json").exists():
      continue
    meta = load(folder)
    for name in ("chat", "stage"):
      with contextlib.suppress(OSError):
        meta["chat_id" if name == "chat" else name] = (folder / name).read_text()
    items.append(meta)
  return {"art": sorted(items, key=lambda m: -m["created"])}


def remove(art_id):
  with locked(art_id, wait=False) as folder:
    shutil.rmtree(folder)
  return {}


MOVES = {"idle": "a calm standing loop", "walk": "a walk that loops", "run": "a run that loops", "attack": "an attack that suits what it holds",
         "hurt": "a short hit reaction", "jump": "a jump: crouch, rise, fall, land", "death": "falling and lying still"}
VIEWS = {"side": "seen from the side, facing right (for a side-on game)", "top": "seen from above at an angle (facing: down), for a top-down game"}


def _brief(body, number, tries):
  """What the first message to the artist says about the choices made on screen."""
  kind = body.get("kind")
  lines = []
  if kind == "character":
    lines = [f"Make: a character, {VIEWS.get(body.get('view'), VIEWS['side'])}, {_number(body.get('height'), 'height', range(24, 141))} pixels tall."]
    moves = [m for m in body.get("moves") or [] if m in MOVES]
    lines.append("Animations: " + ("; ".join(f"{m} ({MOVES[m]})" for m in moves) if moves else "none, one still sprite") + ".")
  elif kind == "scene":
    lines = ["Make: a scene in separate layers, for parallax" + (". Every layer has to repeat sideways without a seam, for a side-scroller." if body.get("repeat") else ".")]
  elif kind == "items":
    lines = ["Make: a set of separate items or props, each its own sprite."]
  elif kind == "ground":
    lines = ["Make: a ground or wall texture that repeats without a seam."]
  elif kind == "effect":
    lines = ["Make: an animated effect."]
  else:
    raise Problem("Choose what to make.")
  if body.get("like"):
    if not re.fullmatch(r"[a-f0-9]{10}", str(body["like"])) or not (ART / body["like"] / "strip.png").exists():
      raise Problem("The artwork whose style to match is gone.")
    lines.append(f"Same style as: {body['like']} (\"{load(ART / body['like'])['title']}\"). Its look is matched for you — you do not pass it.")
  if tries > 1:
    lines.append(f"{tries} artists are each making their own version of this. {TAKES[number]}")
  return lines


def create(body):
  prompt = str(body.get("prompt") or "").strip()
  if not prompt or len(prompt) > 4000:
    raise Problem("Describe what to make first.")
  tries = _number(body.get("tries", 1), "tries", range(1, 4))
  title = " ".join(prompt.split()[:5]).rstrip(",.:;")
  briefs = [_brief(body, number, tries) for number in range(tries)]
  made = []
  for brief in briefs:
    meta = new_artwork(title, prompt, body["kind"])
    if body.get("like"):  # the owner's "Same style as" choice, saved so only it is ever sent as a reference
      store(ART / meta["id"], {**meta, "like": str(body["like"])})
    content = "\n".join([prompt, "", *brief, f"Artwork id: {meta['id']}"])
    try:
      # Create the artist's chat with no opening turn, bind the artwork to it,
      # and only then send the first turn. The artist is pinned to its one piece
      # before it can act (_target), so it is never briefly unbound and mistaken
      # for the owner. The scope keeps the chat out of the owner's recent context.
      chat = _platform("/api/app-chats", {
        "title": f"Art: {title}"[:120], "scope": f"art:{meta['id']}", "scope_label": title[:60],
        "recent_context": False, "system_prompt": (HERE.parent / "artist.md").read_text(),
      })
      bind_artist(ART / meta["id"], chat["id"])
      _platform(f"/api/chats/{chat['id']}/messages", {"content": content, "cid": f"art-{meta['id']}"})
    except Problem:
      shutil.rmtree(ART / meta["id"], ignore_errors=True)
      if made:
        break
      raise
    made.append({**meta, "chat_id": chat["id"]})
  return {"art": made}


def _platform(path, body):
  request = urllib.request.Request(
    os.environ["API_BASE_URL"].rstrip("/") + path, method="POST", data=json.dumps(body).encode(),
    headers={"Authorization": f"Bearer {os.environ['APP_TOKEN']}", "Content-Type": "application/json"},
  )
  try:
    with urllib.request.urlopen(request, timeout=12) as response:
      return json.load(response)
  except urllib.error.HTTPError as error:
    try:
      detail = json.load(error).get("detail")
    except ValueError:
      detail = None
    raise Problem((detail.get("message") if isinstance(detail, dict) else detail) or "The artist could not be started.") from error
  except OSError as error:
    raise Problem("The artist could not be started. Try again.") from error
