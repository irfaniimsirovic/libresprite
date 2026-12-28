import { Plus } from '@openai/apps-sdk-ui/components/Icon'
import { doing, useImage } from './art.js'

function Tile({ item, art, onOpen }) {
  const running = art.running(item)
  const tiled = item.kind === 'ground'
  const image = useImage(art, item, tiled ? 'strip.png' : `big.${item.format}`)
  const state = running ? doing(item) : item.version ? '' : 'Not finished'
  return (
    <button className="la-tile" data-kind={item.kind} onClick={() => onOpen(item.id)}>
      <span className="la-art">
        {image && (tiled ? <i className="la-tiled" style={{ backgroundImage: `url(${image})` }} /> : <img src={image} alt="" />)}
        {state && <em data-alone={!image}>{state}</em>}
      </span>
      <b>{item.title}</b>
    </button>
  )
}

export function Gallery({ art, onOpen }) {
  return (
    <>
      <main className="la-page">
        {art.error && <p className="la-error" role="alert">{art.error}</p>}
        <section className="la-grid" aria-label="Your art">
          {art.items?.map(item => <Tile key={item.id} item={item} art={art} onOpen={onOpen} />)}
        </section>
      </main>
      <footer className="la-foot">
        <button className="la-go" onClick={() => onOpen('new')}><Plus /> New art</button>
      </footer>
    </>
  )
}
