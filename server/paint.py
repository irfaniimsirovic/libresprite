"""The agents' paint tool: an image model paints, the free agent-sprite-forge
kit reads the painting back as true pixels, and the result joins the artwork.

The painter is the owner's own ChatGPT connection, run by the kit as a
read-only one-picture job that has the image tool and nothing else. Artists
themselves run in a locked room without an image tool; this is their brush.
Everything a painting went through stays in the artwork's work/ folder, which
artists can look at.
"""
import contextlib, fcntl, json, os, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

import ase, studio
from studio import Problem

HOME = Path("/data/libresprite")
KIT = HOME / "forge/skills"
EFFECTS = HOME / "pixelfx"
# An app-owned folder kept empty on purpose: the kit looks here for its separate
# provider settings file (agent-sprite-forge/config.json under XDG_CONFIG_HOME),
# finds nothing, and so the painting route uses only the owner's Codex sign-in.
NO_FORGE_CONFIG = HOME / "forge-config"
SLOTS = 6  # paintings at once, over all artists
PAINT_SECONDS = 260
MAGENTA = (255, 0, 255)
CRAFT = (
  "The work of a master pixel artist for a modern, richly detailed 2D game: every pixel of the art is a flat square, all squares the "
  "same size on one regular grid that starts at the corner of the picture, one flat colour per square, hard edges, no blur, no "
  "gradients, no smooth lines. Every material has three or four tones built from clean clusters of pixels, shadows shift cooler, "
  "lights warmer, no lonely pixels. No text, no letters, no logo, no watermark, no border."
)
FACINGS = {
  "right": "Seen from the side (profile to three-quarter), clearly facing RIGHT.",
  "left": "Seen from the side (profile to three-quarter), clearly facing LEFT.",
  "front": "Seen from the front, facing the viewer.",
  "back": "Seen from behind, facing away from the viewer.",
  "down": "For a game seen from above at a steep angle (three-quarter top-down view): the figure faces the viewer, a little more of the top of the head and shoulders shows, the legs are slightly shortened.",
}
SHAPES = {"wide": ((1536, 1024), "wide image (3:2)"), "tall": ((1024, 1536), "tall image (2:3)"), "square": ((1024, 1024), "square image")}


# --- running the kit ----------------------------------------------------------

def _helper_env(codex=False):
  """A clean, minimal environment for a kit helper: none of the app's service
  environment (its token, storage path, API base) and no sign-in directory. Only
  the painting helper reaches the owner's ChatGPT, and only through the Codex
  home Möbius itself hands this service (CODEX_HOME) — the app keeps no copy or
  link of the sign-in and never touches the shared sign-in tree."""
  env = {name: os.environ[name] for name in
         ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "TMP", "TEMP") if name in os.environ}
  env["NO_COLOR"] = "1"
  # The Codex route is the only one this app ever uses. Send no provider API keys
  # (the copied names above carry none) and point the kit's provider-settings
  # lookup at an empty app-owned folder, so the Codex-only route reads no separate
  # Forge provider settings — not a config file, not another provider's key.
  NO_FORGE_CONFIG.mkdir(parents=True, exist_ok=True)
  env["XDG_CONFIG_HOME"] = str(NO_FORGE_CONFIG)
  if codex:
    home = os.environ.get("CODEX_HOME")
    if not home:
      raise Problem("This Möbius has not connected a ChatGPT for painting. Ask the owner to sign in "
                    "to Codex in Settings, then try again.")
    env["CODEX_HOME"] = home
  return env


def kit(tool, *args, seconds=180, codex=False):
  if not KIT.is_dir() or not EFFECTS.is_dir():
    raise Problem("The art tools are still being installed. Try again in a few minutes.")
  done = subprocess.run(
    [sys.executable, str(studio.HERE / "forge.py"), tool, *map(str, args)],
    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=seconds,
    env=_helper_env(codex),
  )
  lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
  if done.returncode in (0, 4) and lines:
    return json.loads(lines[-1])
  said = [line for line in (done.stderr + "\n" + done.stdout).splitlines() if "error" in line.lower()]
  raise Problem((said[-1] if said else "The pixel tool failed.")[:600])


@contextlib.contextmanager
def slot():
  (HOME / "run").mkdir(exist_ok=True)
  while True:
    for number in range(SLOTS):
      lock = open(HOME / "run" / f"paint-{number}.lock", "w")
      try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
      except OSError:
        lock.close()
        continue
      with lock:
        yield
      return
    time.sleep(1)


def painting(words, out, *references, size=(1024, 1024)):
  """One picture from the image model; returns its path."""
  out.parent.mkdir(parents=True, exist_ok=True)
  order = out.with_name(out.name + ".txt")
  order.write_text(words)
  extra = [part for reference in references for part in ("--reference", reference)]
  for last in (False, True):
    shutil.rmtree(out, ignore_errors=True)
    try:
      with slot():
        answer = kit("generate2dmedia/route_media", "image", "--route", "local:codex-cli", "--prompt-file", order, *extra,
                     "--size", f"{size[0]}x{size[1]}", "--out-dir", out, "--timeout", PAINT_SECONDS, seconds=PAINT_SECONDS + 40, codex=True)
      return Path(answer["artifact"])
    except (Problem, subprocess.TimeoutExpired) as error:
      if last:
        raise Problem(f"The image generator did not paint this ({str(error)[:400]}). It uses the owner's ChatGPT connection: if this "
                      "repeats, tell the owner it is not signed in or has reached its limit for now.") from error


def together(jobs):
  with ThreadPoolExecutor(max_workers=max(1, len(jobs))) as pool:
    return [job.result() for job in [pool.submit(*job) for job in jobs]]


def grid():
  sys.path.insert(0, str(KIT / "generate2dsprite/scripts"))
  import forge_pixelgrid
  return forge_pixelgrid


# --- pixels -------------------------------------------------------------------

def pixels(path):
  return np.asarray(Image.open(path).convert("RGBA")).copy()


def read_field(path, columns, rows):
  """A picture filled edge to edge, whose pixel count is known: one colour a square."""
  picture = np.asarray(Image.open(path).convert("RGB"))
  xs, ys = np.linspace(0, picture.shape[1], columns + 1), np.linspace(0, picture.shape[0], rows + 1)
  taps = np.linspace(0.3, 0.7, 3)
  at_x = np.concatenate([xs[:-1] + t * np.diff(xs) for t in taps]).astype(int).reshape(3, columns)
  at_y = np.concatenate([ys[:-1] + t * np.diff(ys) for t in taps]).astype(int).reshape(3, rows)
  samples = np.stack([picture[at_y[j]][:, at_x[i]] for j in range(3) for i in range(3)])
  # The sample closest to all others is a colour the painting has; a mean would not be.
  spread = np.abs(samples[:, None].astype(int) - samples[None]).sum(axis=(1, 4))
  return np.take_along_axis(samples, spread.argmin(axis=0)[None, ..., None], axis=0)[0]


def field_size(path, size, guess=4):
  """How many squares the painter really laid over a full picture."""
  pg = grid()
  picture = np.asarray(Image.open(path).convert("RGB"), np.float32)
  height, width = picture.shape[:2]
  found = pg.find_cells(pg.change_profile(picture, 1, 0, height), pg.change_profile(picture, 0, 0, width))
  cells = [value for value in found["cell"] if value]
  cell = min(cells) if cells else guess
  if not 3 <= cell <= 16:
    cell = guess
  return round(width / cell), round(height / cell)


def fewer(images, count):
  """The same few colours over all images (RGBA arrays, changed in place)."""
  pg = grid()
  colours = np.concatenate([image[image[..., 3] > 0][:, :3] for image in images])
  kinds, back = np.unique(colours, axis=0, return_inverse=True)
  if len(kinds) > count:
    coarse, index = np.unique(kinds >> 2, axis=0, return_inverse=True)
    middle = np.stack([np.bincount(index.ravel(), kinds[:, c], len(coarse)) / np.bincount(index.ravel(), minlength=len(coarse)) for c in range(3)], 1)
    kinds = pg.fewer_colours(middle.round().astype(np.uint8), count)[index.ravel()]
  _spread(images, kinds[back.ravel()])


def to_palette(images, palette):
  pg = grid()
  wanted = palette if isinstance(palette, np.ndarray) else np.array([studio._color(c)[:3] for c in palette], np.uint8)
  colours = np.concatenate([image[image[..., 3] > 0][:, :3] for image in images])
  kinds, back = np.unique(colours, axis=0, return_inverse=True)
  near = ((pg.to_oklab(kinds.astype(np.float32))[:, None] - pg.to_oklab(wanted.astype(np.float32))[None]) ** 2).sum(-1).argmin(1)
  _spread(images, wanted[near][back.ravel()])


def _spread(images, colours):
  at = 0
  for image in images:
    solid = image[..., 3] > 0
    image[solid, :3] = colours[at:at + solid.sum()]
    at += solid.sum()


def enlarged(image, zoom, ground, target, room=(0, 0, 0, 0)):
  height, width = image.shape[:2]
  left, top, right, bottom = room
  board = Image.new("RGB", ((width + left + right) * zoom, (height + top + bottom) * zoom), tuple(ground))
  big = Image.fromarray(image).resize((width * zoom, height * zoom), Image.NEAREST)
  board.paste(big, (left * zoom, top * zoom), big)
  board.save(target)
  return target


def figure(image):
  """Cropped to what is painted; returns it with its place."""
  ys, xs = np.nonzero(image[..., 3])
  if not len(xs):
    raise Problem("That clip is empty.")
  box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
  return image[box[1]:box[3], box[0]:box[2]].copy(), box


# --- the artwork ----------------------------------------------------------------

def frames_of(folder):
  """Every frame as LibreSprite shows it, layers together."""
  meta = studio.load(folder)
  strip = pixels(folder / "strip.png" if (folder / "strip.png").exists() else folder / "sheet.png")
  width = meta["width"]
  return [strip[:, i * width:(i + 1) * width].copy() for i in range(meta["frames"])]


def save(folder, meta, drawing, clip=None):
  """Writes `drawing` (what ase.write takes) as the artwork, through LibreSprite."""
  colours = sorted({c for cel in drawing["cels"].values() for c in map(tuple, np.unique(np.frombuffer(bytes(cel), np.uint8).reshape(-1, 4), axis=0)) if c[3]})
  drawing["palette"] = [tuple(int(v) for v in c) for c in colours[:256]]
  shape = {"width": drawing["width"], "height": drawing["height"], "durations": drawing["durations"],
           "layers": [layer[0] for layer in drawing["layers"]], "tags": drawing["tags"]}
  draft = folder / "work" / "next.ase"
  draft.parent.mkdir(exist_ok=True)
  draft.write_bytes(ase.write(**drawing))
  try:
    return studio._export(draft, folder, meta, shape, clip)
  finally:
    draft.unlink(missing_ok=True)


def one_frame(layers):
  """A still drawing from (name, image) layers, bottom first."""
  height, width = layers[0][1].shape[:2]
  return {"width": width, "height": height, "layers": [(name, 3, 0, 255) for name, _ in layers], "durations": [100], "tags": [],
          "cels": {(i, 0): image.tobytes() for i, (_, image) in enumerate(layers)}}


def put_clip(folder, meta, name, images, durations, anchor):
  """Adds or replaces the clip `name`; `anchor` is the ground point in `images`."""
  drawing = ase.read((folder / "art.ase").read_bytes())
  home = ground_point(folder, drawing)
  old = [tag for tag in drawing["tags"] if tag[0] == name]
  gone = {f for _, a, b, _ in old for f in range(a, b + 1)}
  start = min(gone) if gone else len(drawing["durations"])
  keep = [f for f in range(len(drawing["durations"])) if f not in gone]
  left, top = max(home[0], anchor[0]), max(home[1], anchor[1])
  height, width = images[0].shape[:2]
  new_w = left + max(drawing["width"] - home[0], width - anchor[0])
  new_h = top + max(drawing["height"] - home[1], height - anchor[1])
  if max(new_w, new_h) > 640 or len(keep) + len(images) > 160:
    raise Problem("This artwork has grown too big. Make this move as a new artwork.")

  def placed(image, at):
    canvas = np.zeros((new_h, new_w, 4), np.uint8)
    x, y = left - at[0], top - at[1]
    canvas[y:y + image.shape[0], x:x + image.shape[1]] = image
    return canvas.tobytes()

  order = [f for f in keep if f < start] + [None] * len(images) + [f for f in keep if f > start]
  cels, times, moved = {}, [], {}
  fresh = 0
  for index, source in enumerate(order):
    if source is None:
      cels[0, index] = placed(images[fresh], anchor)
      times.append(durations[fresh])
      fresh += 1
      continue
    moved[source] = index
    times.append(drawing["durations"][source])
    for layer in range(len(drawing["layers"])):
      cel = drawing["cels"].get((layer, source))
      if cel:
        cels[layer, index] = placed(np.frombuffer(bytes(cel), np.uint8).reshape(drawing["height"], drawing["width"], 4), home)
  first = order.index(None)
  tags = [(n, moved[a], moved[b], way) for n, a, b, way in drawing["tags"] if n != name] + [(name, first, first + len(images) - 1, 0)]
  drawing.update(width=new_w, height=new_h, durations=times, cels=cels, tags=sorted(tags, key=lambda t: t[1]))
  return save(folder, meta, drawing, name)


def tag_frame(drawing, name):
  for tag in drawing["tags"]:
    if tag[0] == name:
      return tag[1]
  raise Problem(f"There is no clip called {name!r}. There are: {', '.join(t[0] for t in drawing['tags']) or 'none'}.")


def ground_point(folder, drawing, frame=0):
  """Where the first frame stands: middle of the feet, first row under them."""
  image = frames_of(folder)[frame]
  body, box = figure(image)
  middle, base = grid().boots(body)
  return int(box[0] + middle), int(box[1] + base + 1)


def result(folder, meta, facts, **more):
  return {
    "art_id": meta["id"], "version": meta["version"], "size": [meta["width"], meta["height"]], "frames": meta["frames"],
    "layers": meta["layers"], "clips": [f"{c['name']}: {c['to'] - c['from'] + 1} drawings" for c in meta.get("clips", [])],
    **facts, **more, "look_at": str(folder / "preview.png"),
    "next": "Open look_at with your image reader and judge it honestly before you go on. When all is done, leave the owner a line with make: note.",
  }


# --- what can be painted ----------------------------------------------------------

def _words(args, name="words", most=4000):
  value = str(args.get(name) or "").strip()
  if not value:
    raise Problem(f"Say what to paint in `{name}`.")
  return value[:most]


def remember_like(art_id, like):
  """Save, on the artwork, the one other artwork the owner chose as its style
  reference. This is set only when the artwork is created (the owner's "Same
  style as" choice on the New art screen, or the owner's own agent starting a
  fresh piece); an artist painting the piece can never set or change it."""
  if not like:
    return
  if not re.fullmatch(r"[a-f0-9]{10}", str(like)) or not (studio.ART / str(like) / "strip.png").exists():
    raise Problem("The artwork in `like` has nothing painted yet.")
  folder = studio.ART / art_id
  studio.store(folder, {**studio.load(folder), "like": str(like)})


def _style(meta, work):
  """The style reference to send with the painting: only the other artwork the
  owner chose when this piece was created (saved as meta["like"]). An id an
  artist supplies is never used, so no artwork the owner did not pick is sent to
  ChatGPT."""
  like = meta.get("like")
  if not like:
    return "", []
  # No lock: files are replaced whole, and its own artist may be at work for minutes.
  other = studio.ART / str(like)
  if not re.fullmatch(r"[a-f0-9]{10}", str(like)) or not (other / "strip.png").exists():
    return "", []  # the owner's chosen reference is gone; paint without it rather than fail
  body, _ = figure(frames_of(other)[0])
  height, width = body.shape[:2]
  body = body[:min(height, 256), :min(width, 384)]
  zoom = max(1, min(10, 1000 // max(body.shape[:2])))
  target = enlarged(body, zoom, (120, 120, 128), work / "like.png", (4, 4, 4, 4))
  return ("\n\nThe LAST attached image is finished art of the same game. Match its manner exactly: how fine the pixels are, the outline, "
          "the shading, the mood of the colours. Take nothing of what it shows."), [target]


def character(folder, meta, args, work):
  words = _words(args)
  facing = args.get("facing") or "right"
  if facing not in FACINGS:
    raise Problem(f"facing is one of {', '.join(FACINGS)}.")
  height = args.get("height")
  if height is not None:
    studio._number(height, "height", range(24, 141))
  style, look = _style(meta, work)
  key = "green" if re.search(r"\b(blue|navy|azure|indigo|cobalt)\b", words, re.I) else "blue"
  if key == "green" and re.search(r"\b(green|olive|lime|emerald|moss)\b", words, re.I):
    key = "magenta"
  code = {"blue": "#0000FF", "green": "#00FF00", "magenta": "#FF00FF"}[key]
  made = painting(
    f"Create exactly ONE square image: ONE finished pixel-art game sprite.\n\nWho or what: {words}\n\n{FACINGS[facing]} It stands with its "
    f"weight on the ground, at the ready, unless said otherwise.\n\n{CRAFT} The sprite is about 100 pixels tall and is shown enlarged ten "
    "times: squares of 10 by 10 px. Natural proportions, neither squat nor chibi, unless said otherwise. A dark outline one pixel wide, "
    "tinted by what it borders. The face reads: brow, an eye with a dark pixel and a light pixel, nose, mouth, jaw shadow. Hands and what "
    "they hold are readable.\n\nThe figure fills about 80 percent of the height, centred, nothing touches the edge. The background is flat "
    f"pure {key} ({code}) everywhere; no pure {key} on the figure, no shadow, no floor, no glow.{style}",
    work / "painting", *look)
  sprite = None
  if not height:
    # Its own size, when the painter kept its squares large enough to read.
    with contextlib.suppress(Problem):
      kit("generate2dsprite/pixel_look", "master", "--image", made, "--name", "sprite", "--colors", 40, "--output-dir", work / "sprite")
      sprite = pixels(work / "sprite/sprite.png")
  if sprite is None:
    sprite = _sized(made, code, work, height or 120, words)
  if args.get("palette"):
    to_palette([sprite], args["palette"])
  drawing = one_frame([("art", sprite)])
  drawing["tags"] = [("stand", 0, 0, 0)]
  meta.update(kind="character", who=words, facing={"stand": facing})
  shutil.rmtree(folder / "work/moves", ignore_errors=True)
  facts = save(folder, meta, drawing, "stand")
  return result(folder, meta, facts, painting=str(made))


def _sized(made, code, work, height, words):
  """The painting drawn again as a sprite of a planned height: a shrunk copy
  gives the size and the place, the painting gives every detail."""
  picture = pixels(made)
  far = np.sqrt(((picture[..., :3].astype(np.float32) - np.array(list(bytes.fromhex(code[1:])), np.float32)) ** 2).sum(-1))
  picture[far < 130] = 0
  Image.fromarray(figure(picture)[0]).save(work / "design.png")
  ask = work / "sized-order"
  kit("generate2dsprite/pixel_look", "ask-redraw", "--design", work / "design.png", "--height", height, "--subject",
      " ".join(words.split())[:700], "--output-dir", ask)
  order = (ask / "prompt.txt").read_text()
  for old, new in (
    ("It shows WHO to draw: the design and the colours, not its style and not its proportions.",
     "It is the finished large painting of this character: it shows WHO to draw, how every part looks, the exact colours and the quality of the pixel work."),
    ("drawn as a sprite of the same game by the same pixel artist, right after the first sprite.",
     "drawn as a finished sprite of the same game by a master pixel artist. The first figure is only a rough made by a machine: it lost the "
     "face, the strands of hair, the hands and the folds. Do NOT copy its pixels. Take only its size, place and pose from it, and draw every part anew from the SECOND image."),
    ("It is not more detailed than the first figure.",
     "It is clearly better drawn than the first figure: a real face, separate locks of hair, readable hands and clothing, clean clusters of pixels."),
  ):
    if old not in order:
      raise Problem("The sprite kit changed its order; the app needs an update.")
    order = order.replace(old, new)
  made = painting(order, work / "sized-painting", ask / "reference.png", ask / "design.png", size=(1536, 1024))
  kit("generate2dsprite/pixel_look", "redraw", "--image", made, "--request", ask, "--name", "sprite", "--colors", 40, "--output-dir", work / "sized")
  return pixels(work / "sized/sprite.png")


def _base(folder, drawing, name, target):
  """The first drawing of a clip as a sprite of its own, for the kit."""
  body, _ = figure(frames_of(folder)[tag_frame(drawing, name)])
  Image.fromarray(body).save(target)
  return body


def view(folder, meta, args, work):
  """The same character from another side, as a new standing clip."""
  sides = {"back": "back", "front": "front", "left": "side-left", "right": "side-right"}
  facing = args.get("facing")
  if facing not in sides:
    raise Problem("facing is one of back, front, left, right.")
  drawing = ase.read((folder / "art.ase").read_bytes())
  _base(folder, drawing, args.get("base") or "stand", work / "base.png")
  extra = ["--detail", args["words"]] if args.get("words") else []
  kit("generate2dsprite/pixel_look", "ask-view", "--master", work / "base.png", "--view", sides[facing], *extra, "--output-dir", work / "order")
  made = painting((work / "order/prompt.txt").read_text(), work / "painting", work / "order/reference.png", size=(1536, 1024))
  said = kit("generate2dsprite/pixel_look", "view", "--image", made, "--request", work / "order", "--name", "view", "--output-dir", work / "view")
  name = str(args.get("name") or f"stand_{facing}")[:40]
  sprite = pixels(work / "view/view.png")
  middle, base = grid().boots(sprite)
  meta["facing"] = {**meta.get("facing", {}), name: facing}
  facts = put_clip(folder, meta, name, [sprite], [100], (int(middle), int(base) + 1))
  return result(folder, meta, facts, painting=str(made), warnings=said["warnings"])


def change(folder, meta, args, work):
  """One change to what is there. A character keeps every other pixel."""
  words = _words(args)
  drawing = ase.read((folder / "art.ase").read_bytes())
  if meta.get("kind") == "character":
    name = args.get("base") or "stand"
    frame = tag_frame(drawing, name)
    _base(folder, drawing, name, work / "base.png")
    kit("generate2dsprite/pixel_look", "ask-pose", "--master", work / "base.png", "--change", words, "--output-dir", work / "order")
    made = painting((work / "order/prompt.txt").read_text(), work / "painting", work / "order/reference.png")
    said = kit("generate2dsprite/pixel_look", "pose", "--image", made, "--request", work / "order", "--name", "pose", "--output-dir", work / "pose")
    sprite = pixels(work / "pose/pose.png")
    if args.get("palette"):
      to_palette([sprite], args["palette"])
    middle, base = grid().boots(sprite)
    if name == "stand" and args.get("identity", True):
      meta["who"] = f"{meta.get('who', '')} Changed since: {words}"[:4000]
    facts = put_clip(folder, meta, name, [sprite], [drawing["durations"][frame]], (int(middle), int(base) + 1))
    stale = [c["name"] for c in meta["clips"] if c["name"] != name]
    return result(folder, meta, facts, painting=str(made), warnings=said.get("warnings", []),
                  still_the_old_look=stale)
  if meta.get("kind") not in ("scene", "ground") or len(drawing["durations"]) != 1:
    raise Problem("Paint this one again with better words instead, or fix small things with the draw tool.")
  layers = [layer[0] for layer in drawing["layers"]]
  layer = args.get("layer") or layers[0]
  if layer not in layers:
    raise Problem(f"layer is one of: {', '.join(layers)}.")
  index = layers.index(layer)
  width, height = drawing["width"], drawing["height"]
  before = np.frombuffer(bytes(drawing["cels"][index, 0]), np.uint8).reshape(height, width, 4).copy()
  zoom = max(1, 1536 // max(width, height))
  enlarged(before, zoom, MAGENTA, work / "before.png")
  cut = not before[..., 3].all()
  made = painting(
    f"Reproduce the attached pixel-art picture exactly: the same size, everything in the same place, the same grid of square pixels, the same "
    f"colours.{' Whatever is flat pure magenta (#FF00FF) stays flat pure magenta.' if cut else ''}\n\nTHE ONLY CHANGE: {words}\n\n{CRAFT}",
    work / "painting", work / "before.png", size=(1536, 1024) if width > height else (1024, 1536) if height > width else (1024, 1024))
  after = _cut_out(read_field(made, width, height)) if cut else _solid(read_field(made, width, height))
  fewer([after], 96)
  drawing["cels"][index, 0] = after.tobytes()
  return result(folder, meta, save(folder, meta, drawing), painting=str(made))


def _solid(rgb):
  return np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])


def _cut_out(rgb):
  """Magenta becomes empty, and cells tinted by it at the edge go too."""
  pg = grid()
  image = _solid(rgb)
  far = np.sqrt(((rgb.astype(np.float32) - np.array(MAGENTA, np.float32)) ** 2).sum(-1))
  image[far < 110] = 0
  pg.drop_key_near(image, np.array(MAGENTA, np.float32))
  pg.drop_key_tinted(image, MAGENTA)
  # What the painter blended with magenta along an edge loses exactly that share of it.
  empty = np.pad(image[..., 3] == 0, 1, constant_values=False)
  near = np.any([np.roll(empty, (y, x), (0, 1))[1:-1, 1:-1] for y in (-1, 0, 1) for x in (-1, 0, 1)], axis=0) & (image[..., 3] > 0)
  spill = image[..., [0, 2]].min(-1).astype(int) - image[..., 1]
  tinted = near & (spill > 14)
  image[tinted, 0] = image[tinted, 0] - spill[tinted]
  image[tinted, 2] = image[tinted, 2] - spill[tinted]
  pg.remove_islands(image, smallest=2)
  image[image[..., 3] == 0] = 0
  return image


def scene(folder, meta, args, work):
  words = _words(args)
  size, called = SHAPES.get(args.get("shape") or "wide", SHAPES["wide"])
  layers = args.get("layers") or []
  if not isinstance(layers, list) or len(layers) > 5 or not all(isinstance(l, dict) and l.get("name") and l.get("words") for l in layers):
    raise Problem("layers is a list of up to 5 {name, words}, the farthest first.")
  style, look = _style(meta, work)
  columns, rows = size[0] // 4, size[1] // 4
  whole = painting(
    f"Create exactly ONE {called}: a finished pixel-art scene for a 2D game, filling the picture edge to edge.\n\nWhat it shows: {words}\n\n"
    f"{CRAFT} The scene is {columns} by {rows} pixels, shown enlarged four times: squares of exactly 4 by 4 px. Rich fine texture, yet every "
    f"shape stays readable and the light has one clear direction. No user interface, no characters unless they are asked for.{style}",
    work / "painting", *look, size=size)
  columns, rows = field_size(whole, size)

  def one(index, layer):
    others = "; ".join(f"{l['name']}: {l['words']}" for i, l in enumerate(layers) if i != index)
    ground = (
      "This layer fills the whole picture: where nearer things stood, simply continue it behind them." if index == 0 else
      "Everything that is not part of this layer is flat pure magenta (#FF00FF), also in the gaps between branches, bars and roofs. No magenta on "
      "the things themselves, no glow or haze blended with the magenta.")
    return painting(
      f"Create exactly ONE {called}, the same size as the attached image.\n\nThe attached image is a finished pixel-art scene of a 2D game. Paint "
      f"only ONE scrolling layer of it, called {layer['name']}: {layer['words']}\n\nEverything on this layer keeps exactly the place, size, colours "
      "and pixel work it has in the attached image, on the same regular grid of square pixels. Where something of another layer stood in front of "
      "it, complete this layer behind it, so that no hole and no trace of the removed thing is left. Leave out completely what belongs to the "
      f"other layers ({others or 'none'}). {ground}\n\nNo text, no border.",
      work / f"layer-{index}", whole, size=size)

  finished = _solid(read_field(whole, columns, rows))
  fewer([finished], 128)
  if layers:
    made = together([(one, i, layer) for i, layer in enumerate(layers)])
    images = [(str(l["name"])[:40], _solid(read_field(p, columns, rows)) if i == 0 else _cut_out(read_field(p, columns, rows)))
              for i, (l, p) in enumerate(zip(layers, made))]
  else:
    images = [("scene", finished)]
  # The colours of the whole scene: it never saw the magenta, so no cast of it stays on a layer.
  to_palette([i for _, i in images], args.get("palette") or np.unique(finished[..., :3].reshape(-1, 3), axis=0))
  meta["kind"] = "scene"
  return result(folder, meta, save(folder, meta, one_frame(images)), painting=str(whole))


def repeat(folder, meta, args, work):
  """Makes the layers of a scene run on sideways without a seam, for scrolling."""
  if meta.get("kind") != "scene":
    raise Problem("Only a scene can be made to repeat sideways.")
  drawing = ase.read((folder / "art.ase").read_bytes())
  names = [layer[0] for layer in drawing["layers"]]
  chosen = [args["layer"]] if args.get("layer") else names
  if set(chosen) - set(names):
    raise Problem(f"layer is one of: {', '.join(names)}.")
  width, height = drawing["width"], drawing["height"]
  zoom = max(1, 1536 // max(width, height))
  size = (1536, 1024) if width > height else (1024, 1536) if height > width else (1024, 1024)

  def one(name):
    index = names.index(name)
    image = np.roll(np.frombuffer(bytes(drawing["cels"][index, 0]), np.uint8).reshape(height, width, 4), width // 2, 1).copy()
    cut = not image[..., 3].all()
    enlarged(image, zoom, MAGENTA, work / f"rolled-{index}.png")
    made = painting(
      "Reproduce the attached pixel-art picture, one scrolling layer of a 2D game, exactly: the same size, everything in the same place, the same grid of "
      f"square pixels, the same colours.{' Whatever is flat pure magenta (#FF00FF) stays flat pure magenta.' if cut else ''}\n\nTHE ONLY CHANGE: "
      "through the exact middle runs a straight upright cut where the left and the right half do not belong together. Redraw the middle fifth of the "
      "picture so that both halves run into each other naturally: outlines, ground height, shapes and light continue across it, half things are "
      "completed or replaced by calm ones, and nobody can tell that there was a cut. Leave everything else untouched.",
      work / f"seam-{index}", work / f"rolled-{index}.png", size=size)
    fixed = read_field(made, width, height)
    fixed = _cut_out(fixed) if cut else _solid(fixed)
    left, right = (_seam(image, fixed, round(width * a), round(width * b)) for a, b in ((0.24, 0.41), (0.59, 0.76)))
    across = np.arange(width)[None]
    joined = np.where(((across >= left[:, None]) & (across < right[:, None]))[..., None], fixed, image)
    to_palette([joined], np.unique(image[image[..., 3] > 0][:, :3], axis=0))
    drawing["cels"][index, 0] = np.roll(joined, -(width // 2), 1).tobytes()

  together([(one, name) for name in chosen])
  meta["repeats"] = sorted(set(meta.get("repeats", [])) | set(chosen))
  facts = save(folder, meta, drawing)
  flat = pixels(folder / "strip.png")[:, :width]
  Image.fromarray(np.concatenate([flat, flat], 1)).save(folder / "preview.png")
  return result(folder, meta, facts, note="look_at shows the scene twice side by side: look for a cut at the exact middle.")


def _seam(before, after, start, stop):
  """For every row, the column between start and stop where changing over from one picture to the other shows least."""
  cost = np.abs(before[:, start:stop].astype(np.float32) - after[:, start:stop]).sum(-1) + 1
  total = cost.copy()
  for row in range(1, len(total)):
    above = np.pad(total[row - 1], 1, constant_values=np.inf)
    total[row] += np.minimum(np.minimum(above[:-2], above[1:-1]), above[2:])
  path = np.empty(len(total), int)
  path[-1] = total[-1].argmin()
  for row in range(len(total) - 2, -1, -1):
    low = max(0, path[row + 1] - 1)
    path[row] = low + total[row, low:path[row + 1] + 2].argmin()
  return path + start


def ground(folder, meta, args, work):
  """A texture that repeats without a seam: rolled by half, its seam is repainted in the middle."""
  words = _words(args)
  count = args.get("size", 128)
  if count not in (64, 96, 128):
    raise Problem("size is 64, 96 or 128.")
  style, look = _style(meta, work)
  zoom = 1024 // count if count != 96 else 10
  made = painting(
    f"Create exactly ONE square image: a ground or wall texture of a pixel-art game, filling the whole picture edge to edge.\n\nWhat it shows: "
    f"{words}\n\nEven spread, no single eye-catching thing, no light source, the same brightness everywhere, no vignette, no border. It repeats "
    f"without a seam: what leaves at the right edge continues at the left, what leaves at the bottom continues at the top.\n\n{CRAFT} The texture "
    f"is {count} by {count} pixels, shown enlarged: squares of about {zoom} by {zoom} px.{style}", work / "painting", *look)
  columns, _ = field_size(made, (1024, 1024), 1254 / count)
  tile = read_field(made, columns, columns)
  count = min(count, columns) // 16 * 16  # engines want a size that divides evenly
  rolled = np.roll(tile[:count, :count], (count // 2, count // 2), (0, 1))
  enlarged(_solid(rolled), zoom, (0, 0, 0), work / "rolled.png")
  mended = painting(
    "Reproduce the attached pixel-art texture exactly: the same size, everything in the same place, the same grid of square pixels, the same "
    "colours.\n\nTHE ONLY CHANGE: through the exact middle runs a straight upright cut and a straight level cut where the pattern does not "
    "continue. Redraw the pattern in a band along these two cuts so that it runs on naturally and no cut can be seen. Leave everything near the "
    "outer edges untouched.", work / "seam", work / "rolled.png")
  fixed = read_field(mended, count, count)
  # Only the middle cross is taken; the outer edges are neighbours in the first painting and must stay so.
  off = np.abs(np.arange(count) + 0.5 - count / 2)
  band = count * 0.17
  near = np.minimum(off[None], off[:, None])
  edge = np.minimum(np.minimum(np.arange(count), count - 1 - np.arange(count))[None], np.minimum(np.arange(count), count - 1 - np.arange(count))[:, None])
  noise = np.random.default_rng(7).random((count, count)) * 4
  rolled = np.where(((near + noise < band) & (edge > 2))[..., None], fixed, rolled)
  image = _solid(rolled.astype(np.uint8))
  (to_palette([image], args["palette"]) if args.get("palette") else fewer([image], 32))
  meta["kind"] = "ground"
  facts = save(folder, meta, one_frame([("ground", image)]))
  board = Image.fromarray(np.tile(image, (3, 3, 1)))
  board.resize((board.width * 3, board.height * 3), Image.NEAREST).save(folder / "preview.png")
  return result(folder, meta, facts, painting=str(made), note="look_at shows it repeated three by three: look for seams and for one spot that catches the eye.")


def items(folder, meta, args, work):
  things = args.get("things")
  if not isinstance(things, list) or not 1 <= len(things) <= 25 or not all(isinstance(t, str) and t.strip() for t in things):
    raise Problem('things is a list of 1 to 25 entries like "potion: red health potion in a round bottle".')
  side = next(n for n in (2, 3, 4, 5) if n * n >= len(things))
  count = args.get("size", 32)
  studio._number(count, "size", range(16, 97))
  style, look = _style(meta, work)
  zoom = max(6, int(1024 / side * 0.8 / count))
  rows = "\n".join(f"Row {r + 1}: " + "; ".join(things[r * side:(r + 1) * side]) for r in range(side) if things[r * side:(r + 1) * side])
  empty = f" The last {side * side - len(things)} fields stay empty." if side * side > len(things) else ""
  made = painting(
    f"Create exactly ONE square image: a sheet of {len(things)} separate pixel-art game objects in {side} rows and {side} columns, left to right.\n\n"
    f"{rows}\n{empty}\n{_extra(args)}\n{CRAFT} Each object is about {count} by {count} pixels, shown enlarged {zoom} times: squares of exactly {zoom} by "
    f"{zoom} px. Every object stands alone in the middle of its own field and fills at most 80 percent of it, never touching a neighbour or the "
    "edge. A dark outline one pixel wide. The same light from the upper left on all of them.\n\nThe background is flat pure magenta (#FF00FF) "
    f"everywhere; no magenta on the objects, no shadow, no grid lines, no frames.{style}", work / "painting", *look)
  names = [re.sub(r"[^a-z0-9]+", "_", t.split(":")[0].lower())[:24].strip("_") or f"item_{i + 1}" for i, t in enumerate(things)]
  things = [t.split(":", 1)[-1].strip() for t in things]
  names = [n if n not in names[:i] else f"{n[:28]}_{i + 1}" for i, n in enumerate(names)]
  labels = ",".join(names + ["-"] * (side * side - len(names)))
  sheet = ["generate2dmap/snap_prop_sheet", "--input", made, "--rows", side, "--cols", side, "--labels", labels, "--colors", 32]
  kit(*sheet, "--output-dir", work / "read")
  source = work / "read"
  read = [i for i in json.loads((source / "snap.json").read_text())["items"] if i["status"] == "accepted"]
  blocks = sorted(sum(i["block_px"]) / 2 for i in read)
  if blocks and any(abs(b / blocks[len(blocks) // 2] - 1) > 0.12 for b in blocks):
    # One misread object shows as another square size: read all with the common one.
    source = work / "read-again"
    kit(*sheet, "--period", round(blocks[len(blocks) // 2], 3), "--output-dir", source)
    read = [i for i in json.loads((source / "snap.json").read_text())["items"] if i["status"] == "accepted"]
  found = [(names[i["cell"]], pixels(source / i["image"]["path"])) for i in read]
  missing = [n for n in names if n not in [f for f, _ in found]]
  if not found:
    raise Problem("No objects could be read from the painting. Paint again with plainer words.")
  big = max(max(i.shape[:2]) for _, i in found)
  cell = -(-(big + 2) // 8) * 8
  frames = []
  for _, image in found:
    canvas = np.zeros((cell, cell, 4), np.uint8)
    y, x = (cell - image.shape[0]) // 2, (cell - image.shape[1]) // 2
    canvas[y:y + image.shape[0], x:x + image.shape[1]] = image
    frames.append(canvas)
  (to_palette(frames, args["palette"]) if args.get("palette") else fewer(frames, 96))
  meta["kind"] = "items"
  drawing = {"width": cell, "height": cell, "layers": [("art", 3, 0, 255)], "durations": [500] * len(frames),
             "tags": [(n, i, i, 0) for i, (n, _) in enumerate(found)], "cels": {(0, i): f.tobytes() for i, f in enumerate(frames)}}
  return result(folder, meta, save(folder, meta, drawing), painting=str(made), missing=missing)


def _extra(args):
  return str(args.get("words") or "")[:1500]


# --- movement ---------------------------------------------------------------------

def move(folder, meta, args, work):
  """Six (or fewer) painted key drawings, cleaned at the sprite's own size, then in-betweens."""
  name = re.sub(r"[^a-z0-9_-]+", "_", str(args.get("name") or "").lower()).strip("_")[:30]
  if not name or name == "stand":
    raise Problem("Give the move a short `name`, such as walk or attack.")
  keys = args.get("keys")
  if not isinstance(keys, list) or not 2 <= len(keys) <= 6 or not all(isinstance(k, str) and k.strip() for k in keys):
    raise Problem("keys is a list of 2 to 6 sentences, one a drawing.")
  loop = bool(args.get("loop"))
  gaps = len(keys) if loop else len(keys) - 1
  between = args.get("between") or []
  if between and (not isinstance(between, list) or len(between) != gaps):
    raise Problem(f"between needs {gaps} entries, one for each gap between the drawings{' (the last leads back to the first)' if loop else ''}; null skips one.")
  drawing = ase.read((folder / "art.ase").read_bytes())
  base = args.get("base") or "stand"
  home = folder / "work/moves" / name
  shutil.rmtree(home, ignore_errors=True)
  home.mkdir(parents=True)
  body = _base(folder, drawing, base, home / "sprite.png")
  height, width = body.shape[:2]
  facing = meta.get("facing", {}).get(base, "right")
  seen = {"right": "seen from the side, facing RIGHT", "left": "seen from the side, facing LEFT", "front": "seen from the front",
          "back": "seen from behind", "down": "seen from the front and a little from above"}[facing]
  room = args.get("room") or ([round(width * 1.25), round(height * 1.1)] if loop else [round(max(width, height) * 1.15), round(height * 1.25)])
  plan = {
    "sprite": "sprite.png", "who": " ".join(meta.get("who", "the character").split())[:600], "view": seen,
    "keep": args.get("keep") or "the same face, build, clothes and held things in every drawing, held things always equally long",
    "measure": args.get("head") or _head(body),
    "moves": {name: {"what": _words(args), "keys": keys, "room": room, **({"loop": True} if loop else {})}},
    "sheets": {"k": {"keys": name}},
  }
  if args.get("limbs"):
    plan["limbs"] = str(args["limbs"])[:400]
  _order(plan, home)
  _sheet(home, "k", retry=lambda: plan["moves"][name].pop("room") and _order(plan, home))
  cell = _scale(home, json.loads((home / "ask-k/ask.json").read_text()).get("cell") or 4)
  # Clean copies at the sprite's own size; a large figure gets fewer drawings a sheet.
  plan["libre"] = {"cell": cell}
  key_names = [f"k{i + 1}" for i in range(len(keys))]
  clean = _split(plan, home, "fit", key_names, "abcdef")
  names = [clean[k] for k in key_names]
  middles = {}
  if between:
    wanted = [(i, {"from": names[i], "to": names[(i + 1) % len(names)], "at": 0.5, "say": say}) for i, say in enumerate(between) if say]
    done = _split(plan, home, "between", wanted, "ghijlm")
    middles = {i: done[i] for i, _ in wanted}
  order = []
  times = args.get("ms") or 110
  for i, drawn in enumerate(names):
    whole = times[i] if isinstance(times, list) and i < len(times) else times if isinstance(times, int) else 110
    studio._number(whole, "ms", range(20, 3001))
    share = 0.5 if i in middles else 1
    order.append([drawn, whole * share])
    if i in middles:
      order.append([middles[i], whole * share])
  if args.get("from_stand") and not loop:
    order = [["sprite", 80], *order]
  plan["libre"].update(name=name, order=order, loop=loop, mends=0)
  return _finish_move(folder, meta, plan, home)


def _head(body):
  """A box round the head: what is painted in the top sixth of the figure."""
  height = body.shape[0]
  top = max(6, round(height * 0.19))
  xs = np.nonzero(body[:max(4, round(height * 0.14)), :, 3].any(axis=0))[0]
  return [int(xs.min()), 0, int(xs.max()) + 1, top]


def _order(plan, home):
  (home / "plan.json").write_text(json.dumps({k: v for k, v in plan.items() if k != "libre"}, indent=1))
  return True


def _sheet(home, sheet, retry=None):
  """Order, painting and reading of one sheet of the kit's plan."""
  try:
    asked = kit("generate2dsprite/painted_motion", "ask", "--plan", home / "plan.json", "--sheet", sheet, "--output-dir", home / f"ask-{sheet}")
  except Problem:
    if not retry:
      raise
    retry()
    return _sheet(home, sheet)
  order = home / f"ask-{sheet}"
  size = re.search(r"--size (\d+)x(\d+)", asked["next"])
  made = painting((order / "prompt.txt").read_text() + "\n\nThe flat background colour is only a backdrop: it casts no tint. Every colour of the "
                  "figure is exactly the colour it has in the attached sprite.",
                  home / f"painting-{sheet}", *[order / r for r in asked["references"]],
                  size=(int(size[1]), int(size[2])) if size else (1536, 1024))
  _untint(made, pixels(home / "sprite.png"))
  return kit("generate2dsprite/painted_motion", "read", "--plan", home / "plan.json", "--ask", order, "--painting", made, "--output-dir", home / sheet)


def _scale(home, asked):
  """How many painted pixels one sprite pixel takes on the sheet of key poses.

  The kit reads it from each head. Turned heads, long ears and hats mislead that,
  so it only counts while the heads agree with each other and with the amount of
  figure that was painted.
  """
  read = json.loads((home / "k/drawings.json").read_text())
  heads = sorted(d["cell"] for d in read["drawings"].values() if d.get("cell"))
  painted = np.asarray(Image.open(home / "painting-k/generated.png").convert("RGB")).astype(np.float32)
  far = np.sqrt(((painted - grid().measure_key(painted)) ** 2).sum(-1))
  body = (pixels(home / "sprite.png")[..., 3] > 0).sum()
  area = float(np.sqrt((far > 110).sum() / len(read["drawings"]) / body))
  if not 0.6 < area / asked < 1.7:
    area = asked
  if heads:
    middle = heads[len(heads) // 2]
    if (heads[-1] - heads[0]) / middle < 0.2 and abs(middle / area - 1) < 0.12:
      return round(middle, 3)
  return round(area, 3)


def _untint(path, sprite):
  """Moves a painting's colours back to the sprite's. The backdrop tints them, and
  drawings from two paintings would flicker against each other."""
  pg = grid()
  shutil.copyfile(path, path.with_name("raw.png"))
  picture = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
  far = np.sqrt(((picture - pg.measure_key(picture)) ** 2).sum(-1))
  lab = np.asarray(pg.to_oklab(picture))
  known, count = np.unique(sprite[sprite[..., 3] > 0][:, :3], axis=0, return_counts=True)
  known = np.asarray(pg.to_oklab(known[count >= 4].astype(np.float32)))
  body = lab[far > 150]
  sample = body[:: max(1, len(body) // 20000)]
  shift = np.zeros(3)
  # First one shift for everything, then a small one for each colour of the sprite on
  # its own: brown hair and a red coat can be equally dark and still drift apart.
  for _ in range(3):
    near = ((sample[:, None] + shift - known[None]) ** 2).sum(-1).argmin(1)
    shift = np.clip(np.median(known[near] - sample, 0), -0.04, 0.04)
  near = ((sample[:, None] + shift - known[None]) ** 2).sum(-1).argmin(1)
  own = np.stack([np.median(known[i] - sample[near == i], 0) if (near == i).sum() > 15 else shift for i in range(len(known))])
  own = np.clip(own - shift, -0.03, 0.03)
  kinds, back = np.unique(picture.reshape(-1, 3), axis=0, return_inverse=True)
  moved = np.asarray(pg.to_oklab(kinds)) + shift
  for part in np.array_split(np.arange(len(kinds)), max(1, len(kinds) // 20000)):
    pull = np.exp(-((moved[part][:, None] - known[None]) ** 2).sum(-1) / (2 * 0.03 ** 2)) + 1e-9
    moved[part] += pull @ own / pull.sum(1, keepdims=True)
  weight = np.clip((far - 90) / 60, 0, 1)[..., None]
  lab = lab + (moved[back.ravel()].reshape(lab.shape) - lab) * weight
  fixed = np.where(weight > 0, np.asarray(pg.from_oklab(lab)), picture)
  Image.fromarray(np.clip(fixed.round(), 0, 255).astype(np.uint8)).save(path)


def _split(plan, home, kind, wanted, letters):
  """Spreads drawings over as few sheets as they fit on, painted side by side."""
  for most in (6, 3, 2, 1):
    parts = [wanted[i:i + most] for i in range(0, len(wanted), most)]
    if len(parts) > len(letters):
      continue
    sheets = {}
    for letter, part in zip(letters, parts):
      sheets[letter] = {"fit": "k", "only": part, "cell": plan["libre"]["cell"]} if kind == "fit" else {"between": [entry for _, entry in part]}
    plan["sheets"] = {k: v for k, v in plan["sheets"].items() if k not in letters} | sheets
    _order(plan, home)
    try:
      for letter in sheets:
        trial = home / f"trial-{letter}"
        kit("generate2dsprite/painted_motion", "ask", "--plan", home / "plan.json", "--sheet", letter, "--output-dir", trial)
        shutil.rmtree(trial)
    except Problem as error:
      if "fit" not in str(error) or most == 1:
        raise
      continue
    together([(_sheet, home, letter) for letter in sheets])
    return {(entry if kind == "fit" else entry[0]): f"{letter}{n + 1}"
            for letter, part in zip(letters, parts) for n, entry in enumerate(part)}
  raise Problem("This figure is too large to animate. Paint it again with a smaller height.")


def _finish_move(folder, meta, plan, home):
  libre = plan["libre"]
  name = libre["name"]
  plan["moves"][name]["order"] = " ".join(f"{d}:{max(1, round(ms * 60 / 1000))}" for d, ms in libre["order"])
  _order(plan, home)
  (home / "libre.json").write_text(json.dumps(plan))
  shutil.rmtree(home / "set", ignore_errors=True)
  shutil.rmtree(home / "check", ignore_errors=True)
  checked = kit("generate2dsprite/painted_motion", "check", "--plan", home / "plan.json", "--move", name, "--output-dir", home / "check")
  kit("generate2dsprite/painted_motion", "join", "--plan", home / "plan.json", "--move", name, "--output-dir", home / "set")
  motion = json.loads((home / "set/motion.json").read_text())
  images = [pixels(p) for p in sorted((home / "set/clean").glob("*.png"))]
  warnings = list(checked.get("warnings", []))
  body = (pixels(home / "sprite.png")[..., 3] > 0).sum()
  size = float(np.sqrt(np.median([(i[..., 3] > 0).sum() for i in images]) / body))
  if not 0.88 < size < 1.14:
    warnings.append(f"The figure is about {abs(size - 1):.0%} {'larger' if size > 1 else 'smaller'} here than standing. Compare the heads in look_at; if they differ, paint this move again.")
  times = [max(20, round(ms)) for _, ms in libre["order"]]
  facts = put_clip(folder, meta, name, images, times, [round(v) for v in motion["anchor"]])
  meta["loops"] = {**meta.get("loops", {}), name: libre["loop"]}
  studio.store(folder, meta)
  return result(folder, meta, facts, warnings=warnings, closeups=[str(home / "check/heads.png"), str(home / "check/feet.png")],
                paintings=[str(p) for p in sorted(home.glob("painting-*/generated.png"))])


def mend(folder, meta, args, work):
  """Paints single wrong drawings of a move again, beside their neighbours."""
  name = str(args.get("name") or "")
  home = folder / "work/moves" / re.sub(r"[^a-z0-9_-]", "", name)
  if not (home / "libre.json").exists():
    raise Problem("There is no painted move with that name.")
  plan = json.loads((home / "libre.json").read_text())
  libre = plan["libre"]
  wrong = args.get("wrong")
  if not isinstance(wrong, dict) or not 1 <= len(wrong) <= 3:
    raise Problem('wrong maps 1 to 3 drawing numbers (as in look_at, from 0) to what is wrong and how it has to be, e.g. {"3": "..."}.')
  names = [drawn for drawn, _ in libre["order"]]
  try:
    bad = {int(k): str(v) for k, v in wrong.items()}
    targets = {names[k]: v for k, v in sorted(bad.items())}
  except (ValueError, IndexError) as error:
    raise Problem(f"Drawings of {name} are numbered 0 to {len(names) - 1}.") from error
  if "sprite" in targets:
    raise Problem("That drawing is the standing sprite itself; use `change` on it.")
  around = []
  for index in sorted(bad):
    for near in ((index - 1) % len(names), index, (index + 1) % len(names)):
      if names[near] not in around:
        around.append(names[near])
  libre["mends"] += 1
  sheet = "m" * libre["mends"]
  plan["sheets"][sheet] = {"mend": around[:6], "wrong": targets, "move": name}
  _order(plan, home)
  _sheet(home, sheet)
  fresh = {old: f"{sheet}{i + 1}" for i, old in enumerate(t for t in around if t in targets)}
  libre["order"] = [[fresh.get(d, d), ms] for d, ms in libre["order"]]
  return _finish_move(folder, meta, plan, home)


def breathe(folder, meta, args, work):
  """A calm standing loop from the sprite itself; nothing is painted."""
  drawing = ase.read((folder / "art.ase").read_bytes())
  base = args.get("base") or "stand"
  _base(folder, drawing, base, work / "base.png")
  kit("video2dsprite/pixel_motion", "breath", "--sprite", work / "base.png", "--name", "idle", "--key", "none", "--no-package", "--output-dir", work / "breath")
  images = [pixels(p) for p in sorted((work / "breath").glob("**/frame_*.png"))][:2]
  if len(images) != 2:
    raise Problem("The breathing loop could not be made.")
  middle, ground_row = grid().boots(images[0])
  facts = put_clip(folder, meta, str(args.get("name") or "idle")[:30], images, [620, 520], (int(middle), int(ground_row) + 1))
  meta["loops"] = {**meta.get("loops", {}), str(args.get("name") or "idle")[:30]: True}
  studio.store(folder, meta)
  return result(folder, meta, facts)


# --- effects ----------------------------------------------------------------------

def effects(args):
  """The free effect library, searched by words."""
  catalogue = HOME / "run/effects.json"
  if not catalogue.exists():
    listed = kit("generate2dsprite/fx_pixelfx", "list", "--pixelfx", EFFECTS)["effects"]
    catalogue.write_text(json.dumps(listed))
  wanted = [w for w in re.findall(r"[a-z]+", str(args.get("words") or "").lower()) if len(w) > 2]
  found = []
  for fx in json.loads(catalogue.read_text()):
    text = f"{fx['id']} {fx['description']}".lower()
    score = sum((3 if w in fx["id"] else 1) for w in wanted if w in text)
    if score or not wanted:
      found.append((score, fx))
  found.sort(key=lambda pair: -pair[0])
  if not wanted:
    return {"effects": [fx["id"] for _, fx in found], "next": "Search with a few words for descriptions."}
  return {"effects": [{k: fx[k] for k in ("id", "loop", "seconds", "size", "description")} for _, fx in found[:14]]}


def effect(folder, meta, args, work):
  chosen = str(args.get("effect") or "")
  if not re.fullmatch(r"[a-z0-9]+/[a-z0-9-]+", chosen):
    raise Problem("effect is an id such as fire/fire-ring; find one with make: effects.")
  ramp = args.get("palette") or []
  extra = ["--ramp", ",".join("#" + bytes(studio._color(c)[:3]).hex() for c in ramp)] if ramp else []
  fps = args.get("fps", 15)
  studio._number(fps, "fps", range(6, 31))
  said = kit("generate2dsprite/fx_pixelfx", "render", "--pixelfx", EFFECTS, "--id", chosen, "--fps", fps, *extra, "--output-dir", work / "fx")
  images = [pixels(p) for p in sorted((work / "fx/frames").glob("*.png"))]
  while len(images) > 1 and not images[-1][..., 3].any():
    images.pop()
  if len(images) > 120:
    raise Problem(f"That is {len(images)} drawings; ask for a lower fps.")
  boxes = [figure(i)[1] for i in images if i[..., 3].any()]
  left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
  right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
  images = [i[top:bottom, left:right].copy() for i in images]
  fewer(images, 48)
  name = chosen.split("/")[1]
  drawing = {"width": right - left, "height": bottom - top, "layers": [("effect", 3, 0, 255)], "durations": [round(1000 / fps)] * len(images),
             "tags": [(name, 0, len(images) - 1, 0)], "cels": {(0, i): f.tobytes() for i, f in enumerate(images)}}
  shutil.copyfile(work / "fx/CREDITS.txt", folder / "CREDITS.txt")
  meta.update(kind="effect", loops={name: bool(said["loop"])})
  return result(folder, meta, save(folder, meta, drawing, name))


# --- the tool -----------------------------------------------------------------------

MAKES = {"character": character, "view": view, "change": change, "scene": scene, "repeat": repeat, "ground": ground, "items": items,
         "move": move, "mend": mend, "breathe": breathe, "effect": effect}
FRESH = ("character", "scene", "ground", "items", "effect")
STAGES = {"character": "Painting the character", "view": "Turning the character", "change": "Repainting", "scene": "Painting the scene",
          "ground": "Painting the texture", "repeat": "Joining the edges", "items": "Painting the items", "mend": "Fixing drawings", "breathe": "Adding breathing", "effect": "Making the effect"}


def paint(args, caller_chat=None):
  # The artwork comes from the caller (an artist is pinned to its own piece),
  # never from an id the tool call supplies.
  args = {**args, "art_id": studio._target(args, caller_chat)}
  make = args.get("make")
  if make == "effects":
    return effects(args)
  if make == "note":
    if len(_words(args)) > 140:
      raise Problem("Too long: one line of at most 140 characters. The owner sees the picture, so do not describe it.")
    with studio.locked(args.get("art_id")) as folder:
      studio.store(folder, {**studio.load(folder), "note": _words(args)})
    return {"shown_under_the_artwork": True}
  if make not in MAKES:
    raise Problem(f"make is one of {', '.join([*MAKES, 'effects', 'note'])}.")
  if not args.get("art_id"):
    if make not in FRESH:
      raise Problem("Give the art_id of the artwork to work on.")
    art_id = studio.new_artwork(str(args.get("title") or "Untitled"), "", make)["id"]
    try:
      remember_like(art_id, args.get("like"))  # the owner's own agent may set the style reference here
      return paint({**args, "art_id": art_id})
    except (Problem, ase.Unsupported):
      shutil.rmtree(studio.ART / art_id, ignore_errors=True)
      raise
  with studio.locked(args["art_id"]) as folder:
    meta = studio.load(folder)
    meta.pop("note", None)
    if make not in FRESH and not (folder / "art.ase").exists():
      raise Problem("Nothing has been painted in this artwork yet.")
    if studio.would_replace(folder, make in FRESH) and not args.get("replace"):
      raise Problem("This artwork already has a finished piece. Painting a new one over it would "
                    "throw the old one away; do that only when the owner has asked to start over, "
                    "and then pass replace: true. To adjust what is there, use make: change (or "
                    "view, move, mend, breathe) instead.")
    if make in ("view", "move", "mend", "breathe") and meta.get("kind") != "character":
      raise Problem("Only a painted character can move. Paint one with make: character.")
    if args.get("title"):
      meta["title"] = str(args["title"])[:80]
    work = folder / "work" / f"{int(time.time())}-{make}"
    work.mkdir(parents=True)
    if make in FRESH:
      for key in ("facing", "loops", "who", "repeats"):
        meta.pop(key, None)
      (folder / "CREDITS.txt").unlink(missing_ok=True)
    (folder / "stage").write_text(STAGES.get(make) or f"Animating: {str(args.get('name') or 'move')[:24]}")
    try:
      return MAKES[make](folder, meta, args, work)
    finally:
      (folder / "stage").unlink(missing_ok=True)
      _tidy(folder)


def _tidy(folder):
  """Old paintings are large; the newest tell the story."""
  kept = sorted((p for p in (folder / "work").iterdir() if p.name[:1].isdigit()), reverse=True)
  for old in kept[6:]:
    shutil.rmtree(old, ignore_errors=True)
