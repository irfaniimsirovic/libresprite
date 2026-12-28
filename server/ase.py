"""Reads and writes the parts of the .ase format an agent's drawing needs:
RGBA layers, frame times, tags and a palette, every cel at full canvas size
(LibreSprite's scripts can draw on a cel but cannot add or resize one)."""
import struct, zlib

HEADER = "<IHHHHHIHII B3xHBB"


class Unsupported(ValueError):
  pass


def _chunk(kind, body):
  return struct.pack("<IH", len(body) + 6, kind) + body


def _text(value):
  raw = value.encode()
  return struct.pack("<H", len(raw)) + raw


def write(width, height, layers, durations, tags=(), palette=(), cels=None):
  """`layers` are (name, flags, blend, opacity); `cels` maps (layer, frame) to RGBA bytes."""
  blank = zlib.compress(bytes(width * height * 4))
  frames = []
  for frame, duration in enumerate(durations):
    chunks = []
    if frame == 0:
      if palette:
        entries = b"".join(struct.pack("<H4B", 0, *color) for color in palette)
        chunks.append(_chunk(0x2019, struct.pack("<III8x", len(palette), 0, len(palette) - 1) + entries))
      for name, flags, blend, opacity in layers:
        chunks.append(_chunk(0x2004, struct.pack("<HHHHHHB3x", flags, 0, 0, 0, 0, blend, opacity) + _text(name)))
      if tags:
        body = b"".join(struct.pack("<HHB8x3Bx", a, b, way, 140, 130, 230) + _text(name) for name, a, b, way in tags)
        chunks.append(_chunk(0x2018, struct.pack("<H8x", len(tags)) + body))
    for layer in range(len(layers)):
      pixels = (cels or {}).get((layer, frame))
      data = zlib.compress(bytes(pixels)) if pixels else blank
      chunks.append(_chunk(0x2005, struct.pack("<HhhBH7x", layer, 0, 0, 255, 2) + struct.pack("<HH", width, height) + data))
    body = b"".join(chunks)
    frames.append(struct.pack("<IHHH2xI", len(body) + 16, 0xF1FA, len(chunks), duration, len(chunks)) + body)
  body = b"".join(frames)
  head = struct.pack(HEADER, len(body) + 128, 0xA5E0, len(frames), width, height, 32, 1, 100, 0, 0, 0, len(palette) or 256, 1, 1)
  return head.ljust(128, b"\0") + body


def read(data):
  """The drawing as what `write` takes, every cel at full canvas size."""
  try:
    _, magic, count, width, height, depth = struct.unpack_from("<IHHHHH", data)
    if magic != 0xA5E0:
      raise Unsupported("This is not a LibreSprite file.")
    if depth != 32:
      raise Unsupported("This drawing no longer uses RGB colour, so it can only be drawn again from blank.")
    layers, tags, palette, durations, cels = [], [], [], [], {}
    at = 128
    for frame in range(count):
      size, _, old, duration, new = struct.unpack_from("<IHHH2xI", data, at)
      durations.append(duration)
      spot = at + 16
      for _ in range(new or old):
        length, kind = struct.unpack_from("<IH", data, spot)
        body = data[spot + 6:spot + length]
        spot += length
        if kind == 0x2004:
          flags, group, _, _, _, blend, opacity = struct.unpack_from("<HHHHHHB", body)
          if group:
            raise Unsupported("This drawing uses layer groups, so it can only be drawn again from blank.")
          name = body[18:18 + struct.unpack_from("<H", body, 16)[0]].decode("utf-8", "replace")
          layers.append((name, flags, blend, opacity))
        elif kind == 0x2019:
          first, last = struct.unpack_from("<II", body, 4)
          entry = 20
          for _ in range(first, last + 1):
            named, *color = struct.unpack_from("<H4B", body, entry)
            entry += 6
            if named & 1:
              entry += 2 + struct.unpack_from("<H", body, entry)[0]
            palette.append(tuple(color))
        elif kind == 0x2018:
          spot_tag = 10
          for _ in range(struct.unpack_from("<H", body)[0]):
            a, b, way = struct.unpack_from("<HHB", body, spot_tag)
            size_name = struct.unpack_from("<H", body, spot_tag + 17)[0]
            tags.append((body[spot_tag + 19:spot_tag + 19 + size_name].decode("utf-8", "replace"), a, b, way))
            spot_tag += 19 + size_name
        elif kind == 0x2005:
          layer, x, y, opacity, style = struct.unpack_from("<HhhBH", body)
          if style == 1:
            source = cels.get((layer, struct.unpack_from("<H", body, 16)[0]))
            if source:
              cels[layer, frame] = source
            continue
          w, h = struct.unpack_from("<HH", body, 16)
          pixels = body[20:] if style == 0 else zlib.decompress(body[20:])
          canvas = bytearray(width * height * 4)
          for row in range(max(0, -y), min(h, height - y)):
            left, right = max(0, -x), min(w, width - x)
            if right > left:
              start = ((row + y) * width + left + x) * 4
              canvas[start:start + (right - left) * 4] = pixels[(row * w + left) * 4:(row * w + right) * 4]
          if opacity < 255:
            canvas[3::4] = bytes(a * opacity // 255 for a in canvas[3::4])
          cels[layer, frame] = canvas
      at += size
  except (struct.error, zlib.error, IndexError) as error:
    raise Unsupported("This drawing could not be read.") from error
  return {"width": width, "height": height, "layers": layers, "durations": durations, "tags": tags,
          "palette": palette[:256], "cels": cels}


def full_canvas(data):
  """The same drawing with every cel at full canvas size, plus its shape."""
  drawing = read(data)
  shape = {key: drawing[key] for key in ("width", "height", "durations", "tags")}
  return write(**drawing), {**shape, "layers": [layer[0] for layer in drawing["layers"]]}
