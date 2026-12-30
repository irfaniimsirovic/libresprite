import { useEffect, useState } from 'react'
import { ArrowLeft, ChevronDown } from '@openai/apps-sdk-ui/components/Icon'
import { PICTURES } from './kinds.js'

const KINDS = [['character', 'Character'], ['scene', 'Scene'], ['items', 'Items'], ['ground', 'Ground'], ['effect', 'Effect']]
const MOVES = [['idle', 'Idle'], ['walk', 'Walk'], ['run', 'Run'], ['attack', 'Attack'], ['hurt', 'Hurt'], ['jump', 'Jump'], ['death', 'Death']]
const IDEAS = {
  character: 'A vampire hunter in a long crimson coat with a silver sword',
  scene: 'A snowy mountain village at night with warm windows',
  items: 'Red potion, garlic, wooden stake, old map, gold coins',
  ground: 'Worn cobblestones with moss in the cracks',
  effect: 'A ring of fire that bursts outwards',
}
const START = { kind: 'character', moves: ['idle', 'walk'], view: 'side', height: 72, repeat: true, tries: 1, like: '' }

function Pick({ label, options, value, onChange }) {
  const many = Array.isArray(value)
  return (
    <fieldset className="la-pick">
      <legend>{label}</legend>
      {options.map(([id, text]) => (
        <button type="button" key={id} aria-pressed={many ? value.includes(id) : value === id}
          onClick={() => onChange(!many ? id : value.includes(id) ? value.filter(v => v !== id) : [...value, id])}>{text}</button>
      ))}
    </fieldset>
  )
}

export function NewArt({ art, onBack, onStarted }) {
  const [prompt, setPrompt] = useState('')
  const [choice, setChoice] = useState(START)
  const [open, setOpen] = useState(false)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')
  const { kind, moves, view, height, repeat, tries } = choice
  const finished = art.items?.filter(item => item.version > 0) ?? []
  const like = finished.find(item => item.id === choice.like)
  const set = name => value => setChoice(now => ({ ...now, [name]: value }))

  // The next piece usually belongs to the same game, so the last choices stay.
  useEffect(() => {
    window.mobius.storage.get('choices.json').then(saved => saved && setChoice(now => ({ ...now, ...saved }))).catch(() => {})
  }, [])

  const start = async event => {
    event.preventDefault()
    setStarting(true); setError('')
    try {
      await art.service('art', { ...choice, like: (kind !== 'effect' && like?.id) || undefined, prompt: prompt.trim() })
      window.mobius.storage.set('choices.json', { ...choice, tries: 1 }).catch(() => {})
      art.refresh()
      onStarted()
    } catch (e) { setError(e.message); setStarting(false) }
  }

  const summary = [
    kind === 'character' && (view === 'top' ? 'Top-down' : 'Side view'), kind === 'character' && `${height} px tall`,
    kind === 'scene' && (repeat ? 'Scrolls sideways' : 'Does not scroll'),
    kind !== 'effect' && (like ? `styled like ${like.title}` : 'new style'), tries > 1 && `${tries} versions`,
  ].filter(Boolean).join(', ')

  return (
    <form className="la-new" onSubmit={start}>
      <div className="la-page">
        {onBack && <button type="button" className="la-icon" onClick={onBack} aria-label="Back"><ArrowLeft /></button>}
        <div className="la-kinds" role="group" aria-label="What to make">
          {KINDS.map(([id, text]) => (
            <button type="button" key={id} aria-pressed={kind === id} onClick={() => set('kind')(id)}>
              <img src={PICTURES[id]} alt="" />{text}
            </button>
          ))}
        </div>
        <textarea aria-label="Describe it" rows={4} maxLength={4000} value={prompt} onChange={e => setPrompt(e.target.value)} placeholder={IDEAS[kind]} />
        {kind === 'character' && <Pick label="Animations" value={moves} onChange={set('moves')} options={MOVES} />}
        <button type="button" className="la-more" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span>{summary ? summary[0].toUpperCase() + summary.slice(1) : 'One version'}</span><ChevronDown />
        </button>
        {open && (
          <div className="la-options">
            {kind === 'character' && <Pick label="Game view" value={view} onChange={set('view')} options={[['side', 'Side'], ['top', 'Top-down']]} />}
            {kind === 'character' && <Pick label="Height" value={height} onChange={set('height')} options={[[48, '48 px'], [72, '72 px'], [96, '96 px']]} />}
            {kind === 'scene' && <Pick label="Scrolls sideways" value={repeat} onChange={set('repeat')} options={[[true, 'Yes'], [false, 'No']]} />}
            <Pick label="Versions" value={tries} onChange={set('tries')} options={[[1, '1'], [2, '2'], [3, '3']]} />
            {kind !== 'effect' && finished.length > 0 && (
              <label className="la-like">Same style as
                <select value={like?.id ?? ''} onChange={e => set('like')(e.target.value)}>
                  <option value="">Nothing, a new style</option>
                  {finished.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
                </select>
              </label>
            )}
          </div>
        )}
        <p className="la-send">
          {kind === 'effect'
            ? 'Your description is sent to your connected ChatGPT, which chooses the effect for you. The effect itself comes from a built-in library and is made on your own device. Your art stays in Möbius; nothing is published or shared.'
            : <>To paint, your description{like ? ' and the artwork you chose to match' : ''} {' '}
              {like ? 'are' : 'is'} sent to your connected ChatGPT, which makes the picture under your own account.
              Your finished art stays in Möbius; nothing is published or shared.</>}
        </p>
        {error && <p className="la-error" role="alert">{error}</p>}
      </div>
      <footer className="la-foot">
        <button className="la-go" disabled={!prompt.trim() || starting}>{starting ? 'Starting…' : tries > 1 ? `Make ${tries} versions` : 'Make it'}</button>
      </footer>
    </form>
  )
}
