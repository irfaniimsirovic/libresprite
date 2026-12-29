// The drawing kit an agent's script runs with. It runs in a plain Node process
// that the operating system confines to this one job's folder (server/studio.py
// starts it with Node's permission model: --allow-fs-read/--allow-fs-write point
// only at the job folder, so no other file on the machine can be read or
// written, no program can be started, and no native add-on or worker can be
// loaded). The script is handed only this job's own pixels — nothing of the
// owner's, no other artwork, no sign-in — and writes only pixels back, so it is
// a drawing operation and nothing else. LibreSprite never runs this script.
'use strict'
const fs = require('node:fs')

// Take the network away before the agent's script runs. The process is already
// confined to this one job's folder and holds only this job's pixels, so it has
// nothing of the owner's to send anywhere — but a drawing script has no reason to
// reach the network at all. Neuter every way out: the outbound calls on the
// built-in modules (mutating the cached module reaches a later `import()` of it
// too), and the global fetch and friends. The Socket class itself is left alone
// because the runtime's own stdout is built on it.
;(function () {
  const stop = () => { throw new Error('the network is not available to a drawing script') }
  const neuter = (name, calls) => {
    let mod
    try { mod = require('node:' + name) } catch (e) { return mod }
    for (const call of calls) { try { if (mod[call]) mod[call] = stop } catch (e) {} }
    return mod
  }
  const net = neuter('net', ['connect', 'createConnection'])
  try { if (net && net.Socket && net.Socket.prototype) net.Socket.prototype.connect = stop } catch (e) {}
  neuter('http', ['request', 'get'])
  neuter('https', ['request', 'get'])
  neuter('http2', ['connect'])
  neuter('tls', ['connect'])
  neuter('dgram', ['createSocket'])
  neuter('dns', ['lookup', 'resolve', 'resolve4', 'resolve6', 'lookupService'])
  neuter('dns/promises', ['lookup', 'resolve', 'resolve4', 'resolve6', 'lookupService'])
  for (const name of ['fetch', 'WebSocket', 'XMLHttpRequest', 'EventSource']) {
    try { Object.defineProperty(globalThis, name, { value: undefined, configurable: true }) } catch (e) {}
  }
})()

const INPUT = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
const OUTPUT = process.argv[3]
const W = INPUT.width, H = INPUT.height, FRAMES = INPUT.frames, LAYERS = INPUT.layers, PALETTE = INPUT.palette
const seed = {}
for (const key of Object.keys(INPUT.cels || {})) seed[key] = Buffer.from(INPUT.cels[key], 'base64')
const canvases = {}
const TAU = Math.PI * 2
const parsed = {}
function rgba(c) {
  if (c === null || c === undefined || c === '') return [0, 0, 0, 0]
  if (Array.isArray(c)) return [c[0] | 0, c[1] | 0, c[2] | 0, c.length > 3 ? c[3] | 0 : 255]
  if (typeof c === 'number') return rgba(PALETTE[c])
  if (parsed[c]) return parsed[c]
  let h = String(c).replace('#', '')
  if (h.length === 3 || h.length === 4) h = h.split('').map(x => x + x).join('')
  if (!/^([0-9a-f]{6}|[0-9a-f]{8})$/i.test(h)) throw new Error('not a colour: ' + c)
  return parsed[c] = [0, 2, 4, 6].map(i => i < h.length ? parseInt(h.slice(i, i + 2), 16) : 255)
}
const hex = p => '#' + p.map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('').replace(/^(.{6})ff$/, '$1')
const mix = (a, b, t) => { const p = rgba(a), q = rgba(b); return hex(p.map((v, i) => v + (q[i] - v) * t)) }
const lerp = (a, b, t) => a + (b - a) * t
const ease = t => t * t * (3 - 2 * t)
const wave = (f, amount, phase) => Math.sin((f / FRAMES + (phase || 0)) * TAU) * amount
function random(seed) { let s = (seed | 0) || 1; return () => { s = Math.imul(s ^ (s >>> 15), 0x2c1b3c6d); s = Math.imul(s ^ (s >>> 12), 0x297a2d39); s ^= s >>> 15; s = (s + 0x6d2b79f5) | 0; return ((s ^ (s >>> 14)) >>> 0) / 4294967296 } }

class Canvas {
  constructor(data) { this.data = data }
  has(x, y) { return x >= 0 && y >= 0 && x < W && y < H }
  px(x, y, c) {
    x = Math.round(x); y = Math.round(y)
    if (!this.has(x, y)) return this
    const p = rgba(c), o = (y * W + x) * 4
    this.data[o] = p[0]; this.data[o + 1] = p[1]; this.data[o + 2] = p[2]; this.data[o + 3] = p[3]
    return this
  }
  get(x, y) {
    if (!this.has(x, y)) return null
    const o = (y * W + x) * 4
    return this.data[o + 3] ? hex(Array.from(this.data.slice(o, o + 4))) : null
  }
  rect(x, y, w, h, c) { for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) this.px(x + i, y + j, c); return this }
  box(x, y, w, h, c) { for (let i = 0; i < w; i++) this.px(x + i, y, c).px(x + i, y + h - 1, c); for (let j = 0; j < h; j++) this.px(x, y + j, c).px(x + w - 1, y + j, c); return this }
  dot(x, y, size, c) { const r = size / 2; if (size <= 1) return this.px(x, y, c); for (let j = -Math.ceil(r); j <= r; j++) for (let i = -Math.ceil(r); i <= r; i++) if ((i + .5) ** 2 + (j + .5) ** 2 <= r * r + .3) this.px(Math.round(x) + i, Math.round(y) + j, c); return this }
  line(x0, y0, x1, y1, c, size) {
    const n = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0), 1)
    const steps = Math.ceil(n)
    for (let i = 0; i <= steps; i++) this.dot(Math.round(lerp(x0, x1, i / steps)), Math.round(lerp(y0, y1, i / steps)), size || 1, c)
    return this
  }
  // A smooth stroke through the points; `size` may be [start, end] to taper.
  curve(points, c, size) {
    const [a, b] = Array.isArray(size) ? size : [size || 1, size || 1]
    const at = i => points[Math.max(0, Math.min(points.length - 1, i))]
    const total = points.length - 1
    let last = null
    for (let s = 0; s < total; s++) for (let k = 0; k <= 24; k++) {
      const t = k / 24, p = [at(s - 1), at(s), at(s + 1), at(s + 2)]
      const v = d => .5 * (2 * p[1][d] + (p[2][d] - p[0][d]) * t + (2 * p[0][d] - 5 * p[1][d] + 4 * p[2][d] - p[3][d]) * t * t + (3 * p[1][d] - p[0][d] - 3 * p[2][d] + p[3][d]) * t * t * t)
      const now = [v(0), v(1)]
      this.line(...(last || now), ...now, c, lerp(a, b, (s + t) / total))
      last = now
    }
    return this
  }
  ellipse(cx, cy, rx, ry, c) { for (let y = Math.floor(cy - ry); y <= cy + ry; y++) for (let x = Math.floor(cx - rx); x <= cx + rx; x++) if (((x - cx) / (rx + .3)) ** 2 + ((y - cy) / (ry + .3)) ** 2 <= 1) this.px(x, y, c); return this }
  poly(points, c) {
    const ys = points.map(p => p[1])
    for (let y = Math.floor(Math.min(...ys)); y <= Math.max(...ys); y++) {
      const hits = []
      points.forEach((p, i) => { const q = points[(i + 1) % points.length]; if ((p[1] <= y) !== (q[1] <= y)) hits.push(p[0] + (y - p[1]) / (q[1] - p[1]) * (q[0] - p[0])) })
      hits.sort((m, n) => m - n)
      for (let i = 0; i + 1 < hits.length; i += 2) for (let x = Math.round(hits[i]); x <= Math.round(hits[i + 1]); x++) this.px(x, y, c)
    }
    points.forEach((p, i) => this.line(...p, ...points[(i + 1) % points.length], c))
    return this
  }
  // Rows of characters, one per pixel; `key` maps each to a colour. Space and '.' are skipped.
  grid(x, y, rows, key, flip) {
    rows.forEach((row, j) => [...row].forEach((ch, i) => {
      if (ch === '.' || ch === ' ') return
      if (!(ch in key)) throw new Error("grid: no colour for '" + ch + "'")
      this.px(x + (flip ? row.length - 1 - i : i), y + j, key[ch])
    }))
    return this
  }
  fill(x, y, c) {
    const from = this.get(x, y), to = hex(rgba(c)), stack = [[x, y]]
    if (from === to) return this
    while (stack.length) { const [i, j] = stack.pop(); if (!this.has(i, j) || this.get(i, j) !== from) continue; this.px(i, j, c); stack.push([i + 1, j], [i - 1, j], [i, j + 1], [i, j - 1]) }
    return this
  }
  // fn(x, y, colour) returns the new colour; `each` visits painted pixels only, `every` all of them.
  each(fn) { return this.every((x, y, c) => c === null ? null : fn(x, y, c)) }
  every(fn) { const before = this.copy(); for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) this.px(x, y, fn(x, y, before.get(x, y))); return this }
  recolor(from, to) { const f = hex(rgba(from)); return this.each((x, y, c) => c === f ? to : c) }
  // Adds a line around the painted shape, on the outside.
  outline(c) { const b = this.copy(); return this.every((x, y, k) => k !== null ? k : b.get(x + 1, y) || b.get(x - 1, y) || b.get(x, y + 1) || b.get(x, y - 1) ? c : null) }
  // Checker mix of two colours; level 0..1 decides how much of the second.
  dither(x, y, w, h, a, b, level) { const m = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]; for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) { const t = typeof level === 'function' ? level(i / w, j / h) : level; this.px(x + i, y + j, (m[((y + j) & 3) * 4 + ((x + i) & 3)] + .5) / 16 < t ? b : a) } return this }
  copy() { return new Canvas(new Uint8Array(this.data)) }
  clear() { this.data.fill(0); return this }
  // Draws another canvas onto this one, optionally moved, mirrored or turned (degrees, around ox/oy).
  paste(other, dx, dy, o) {
    o = o || {}; const r = -(o.angle || 0) * Math.PI / 180, ox = o.ox === undefined ? W / 2 : o.ox, oy = o.oy === undefined ? H / 2 : o.oy
    const src = other.copy()
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      let u = x - (dx || 0), v = y - (dy || 0)
      if (r) { const a = u - ox, b = v - oy; u = Math.round(ox + a * Math.cos(r) - b * Math.sin(r)); v = Math.round(oy + a * Math.sin(r) + b * Math.cos(r)) }
      if (o.flipX) u = W - 1 - u
      if (o.flipY) v = H - 1 - v
      const c = src.get(Math.round(u), Math.round(v))
      if (c !== null) this.px(x, y, c)
    }
    return this
  }
  shift(dx, dy) { const was = this.copy(); return this.clear().paste(was, dx, dy) }
}

function on(layer, frame) {
  const l = typeof layer === 'number' ? layer : LAYERS.indexOf(layer), f = frame || 0
  if (!(l >= 0 && l < LAYERS.length)) throw new Error('no layer ' + layer + '; layers are ' + LAYERS.join(', '))
  if (!(f >= 0 && f < FRAMES)) throw new Error('no frame ' + f + '; frames are 0 to ' + (FRAMES - 1))
  const key = l + ':' + f
  if (!canvases[key]) {
    const data = new Uint8Array(W * H * 4)
    const base = seed[key]
    if (base && base.length === data.length) data.set(base)
    canvases[key] = new Canvas(data)
  }
  return canvases[key]
}
const blank = () => new Canvas(new Uint8Array(W * H * 4))

;(function () {
'use strict'
//__SCRIPT__
})()

const out = {}
for (const key of Object.keys(canvases)) out[key] = Buffer.from(canvases[key].data).toString('base64')
fs.writeFileSync(OUTPUT, JSON.stringify(out))
console.log('@@drawn')
