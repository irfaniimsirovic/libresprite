import { useCallback, useEffect, useRef, useState } from 'react'
import { Artwork } from './Artwork.jsx'
import { Gallery } from './Gallery.jsx'
import { NewArt } from './NewArt.jsx'
import { useArt } from './art.js'
import { CSS } from './styles.js'

export default function App({ appId, token }) {
  const art = useArt(appId, token)
  const [place, setPlace] = useState(null) // null: the gallery, 'new', or an artwork's id
  const nav = useRef(null)

  const close = useCallback(() => { nav.current?.close(); nav.current = null; setPlace(null) }, [])
  const open = async where => {
    const handle = window.mobius.nav.open('art', { onBack: () => { nav.current = null; setPlace(null) } })
    nav.current = handle
    const { status } = await handle.outcome
    if (nav.current !== handle) return
    if (status !== 'owned') nav.current = null // no system Back here; the screen has its own
    setPlace(where)
  }
  useEffect(() => () => nav.current?.close(), [])

  const item = art.items?.find(one => one.id === place)
  const empty = art.items?.length === 0
  return (
    <div className="la-root">
      <style>{CSS}</style>
      {item ? <Artwork key={item.id} item={item} art={art} onBack={close} />
        : place === 'new' || empty ? <NewArt art={art} onBack={empty ? null : close} onStarted={close} />
          : <Gallery art={art} onOpen={open} />}
    </div>
  )
}
