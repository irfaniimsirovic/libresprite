import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowUp, Download, Trash } from '@openai/apps-sdk-ui/components/Icon'
import { doing, saveBlob, useImage } from './art.js'

const LINES = [
  'Mixing a red that is not quite tomato.', 'Counting pixels. Losing count. Starting over.', 'Asking the shadows to stay in one place.',
  'Sharpening the smallest brush in the world.', 'Practising the pose in front of a mirror.', 'Arguing with a stubborn left foot.',
  'Adding one more highlight. Just one.', 'Stepping back and squinting at it.', 'Teaching the coat to flap properly.', 'Hiding a mistake behind a barrel.',
]

function Line() {
  const [at, setAt] = useState(() => Math.floor(Math.random() * LINES.length))
  useEffect(() => {
    const timer = setInterval(() => setAt(now => (now + 1) % LINES.length), 7000)
    return () => clearInterval(timer)
  }, [])
  return LINES[at]
}

// A scene as a game shows it: near layers pass quickly, far ones slowly.
function Scrolling({ item, art }) {
  const { file } = art
  const [urls, setUrls] = useState([])
  useEffect(() => {
    let live = true
    const made = []
    Promise.all(item.layers.map((_, i) => file(item, `layer-${i}.png`))).then(blobs => {
      if (live) setUrls(blobs.map(blob => { made.push(URL.createObjectURL(blob)); return made.at(-1) }))
    }).catch(() => {})
    return () => { live = false; made.forEach(url => URL.revokeObjectURL(url)) }
  }, [file, item.id, item.version])
  return urls.map((url, i) => (
    <i key={url} className="la-layer" style={{ backgroundImage: `url(${url})`, animationDuration: `${16 * 1.9 ** (urls.length - 1 - i)}s` }} />
  ))
}

function Picture({ item, art, clip }) {
  const image = useImage(art, item, clip?.file ?? (item.kind === 'ground' ? 'strip.png' : `big.${item.format}`))
  if (item.repeats?.length && item.layers.length > 1) return <Scrolling item={item} art={art} />
  if (!image) return null
  if (item.kind === 'ground') return <i className="la-tiled" role="img" aria-label={item.title} style={{ backgroundImage: `url(${image})` }} />
  return <img src={image} alt={item.title} />
}

// Only for when the artist never got to paint or needs an answer: its own conversation.
function Conversation({ id, onTurn }) {
  const mount = useRef(null)
  useEffect(() => {
    let handle
    let gone = false
    window.mobius.chat({ mount: mount.current, chatId: id, picker: false, onMessageSent: onTurn, onTurnDone: onTurn })
      .then(h => { if (gone) h.destroy(); else handle = h }).catch(() => {})
    return () => { gone = true; handle?.destroy() }
  }, [id, onTurn])
  return <div className="la-chat" ref={mount} />
}

export function Artwork({ item, art, onBack }) {
  const { refresh } = art
  const running = art.running(item)
  const stuck = art.known && !running && item.chat_id && (!item.version || art.asking(item))
  const moving = item.clips.filter(clip => clip.file)
  const [picked, setPicked] = useState(null)
  const clip = moving.find(c => c.name === picked) ?? moving.find(c => c.name === item.shown)
  const [wish, setWish] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [sure, setSure] = useState(false)

  const act = async work => {
    setBusy(true); setError('')
    try { await work() } catch (e) { setError(e.message) }
    setBusy(false)
  }
  const ask = event => {
    event.preventDefault()
    act(async () => { await art.ask(item, wish.trim()); setWish(''); await refresh() })
  }
  const base = item.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'artwork'
  const download = (file, name) => act(async () => saveBlob(await art.file(item, file), name))
  const remove = () => {
    if (!sure) { setSure(true); return }
    act(async () => { await art.service(`art/${item.id}/remove`, {}); onBack(); refresh() })
  }

  return (
    <main className="la-page la-detail">
      <header>
        <button className="la-icon" onClick={onBack} aria-label="Back"><ArrowLeft /></button>
        <h1>{item.title}</h1>
        <button className="la-icon la-remove" data-sure={sure} disabled={busy || running} onClick={remove} onBlur={() => setSure(false)} aria-label={sure ? undefined : 'Delete'}>
          {sure ? 'Delete?' : <Trash />}
        </button>
      </header>
      {item.version > 0 && (
        <div className="la-art la-show" data-kind={item.kind} style={item.kind === 'scene' ? { aspectRatio: `${item.width} / ${item.height}` } : undefined}>
          <Picture item={item} art={art} clip={clip} />
        </div>
      )}
      {moving.length > 1 && (
        <div className="la-clips" role="group" aria-label="Animations">
          {moving.map(c => <button key={c.name} aria-pressed={c === clip} onClick={() => setPicked(c.name)}>{c.name.replaceAll('_', ' ')}</button>)}
        </div>
      )}
      {item.pending_replace && !running && (
        <div className="la-replace" role="alert">
          <p>An artist wants to start this piece over, replacing the finished art. This cannot be undone.</p>
          <div className="la-replace-act">
            <button type="button" className="la-danger" disabled={busy} onClick={() => act(async () => {
              await art.service(`art/${item.id}/replace`, { ok: true })
              if (item.chat_id) await art.ask(item, 'I confirmed starting this piece over, replacing the finished art — go ahead now.')
              await refresh()
            })}>Start over</button>
            <button type="button" disabled={busy} onClick={() => act(async () => {
              await art.service(`art/${item.id}/replace`, { ok: false })
              if (item.chat_id) await art.ask(item, "Keep the current art — don't start over. Adjust what's there instead.")
              await refresh()
            })}>Keep it</button>
          </div>
        </div>
      )}
      {running && <div className="la-work" data-alone={!item.version} aria-live="polite"><b>{doing(item)}</b><span><Line /></span></div>}
      {stuck && <Conversation id={item.chat_id} onTurn={refresh} />}
      {!running && !stuck && (
        <>
          {item.note && <p className="la-words">{item.note}</p>}
          <form className="la-ask" onSubmit={ask}>
            <textarea aria-label="Ask for a change" rows={1} maxLength={4000} value={wish} onChange={e => setWish(e.target.value)}
              placeholder={item.kind === 'character' ? 'Change something or add a move' : 'Change something'} />
            <button aria-label="Send" disabled={!wish.trim() || busy}><ArrowUp /></button>
          </form>
          <p className="la-send">To paint a change — including turning or animating a character, or working a scene into layers — your request and a picture of this artwork are sent to your connected ChatGPT. To add an effect, your request is sent too so it can be chosen for you; the effect itself comes from a built-in library and is made on your own device.</p>
          <button className="la-go" disabled={busy} onClick={() => download('pack.zip', `${base}.zip`)}><Download /> Download for your game</button>
          <button className="la-link" disabled={busy} onClick={() => (clip
            ? download(clip.file, `${base}-${clip.name}.gif`) : download(`big.${item.format}`, `${base}.${item.format}`))}>
            Save as {item.format.toUpperCase()}
          </button>
        </>
      )}
      {error && <p className="la-error" role="alert">{error}</p>}
    </main>
  )
}
