import { useCallback, useEffect, useRef, useState } from 'react'

const WORKING_MS = 4000
const RESTING_MS = 30000

export const doing = item => item.stage || (item.version ? 'Working on it' : 'Planning')

// The gallery, which artists are working, and how to talk to them.
export function useArt(appId, token) {
  const [items, setItems] = useState(null)
  const [chats, setChats] = useState(null)
  const [error, setError] = useState('')
  const auth = useRef(token)
  auth.current = token

  const call = useCallback(async (path, body) => {
    const response = await fetch(path, {
      method: body ? 'POST' : 'GET', cache: 'no-store',
      headers: { Authorization: `Bearer ${auth.current}`, ...(body && { 'Content-Type': 'application/json' }) },
      body: body && JSON.stringify(body),
    })
    if (response.ok) return response
    const answer = await response.json().catch(() => ({}))
    throw new Error(answer.message || answer.detail?.message || 'Möbius did not answer. Try again.')
  }, [])
  const service = useCallback(async (path, body) => (await call(`/api/apps/${appId}/service/${path}`, body)).json(), [appId, call])

  const refresh = useCallback(async () => {
    try {
      const [{ art }, rows] = await Promise.all([service('art'), call('/api/app-chats?limit=100').then(r => r.json())])
      setItems(art)
      setChats(Object.fromEntries(rows.map(row => [row.id, row])))
      setError('')
    } catch (e) { setError(e.message) }
  }, [service, call])

  const row = item => chats?.[item.chat_id]
  const busy = !!items?.some(item => row(item)?.running)
  useEffect(() => {
    let timer
    const stop = window.mobius.onVisibilityChange(visible => {
      clearInterval(timer)
      if (!visible) return
      refresh()
      timer = setInterval(refresh, busy ? WORKING_MS : RESTING_MS)
    })
    return () => { clearInterval(timer); stop() }
  }, [refresh, busy])

  const file = useCallback(async (item, name) => (await call(`/api/storage/apps/${appId}/art/${item.id}/${name}`)).blob(), [appId, call])
  const ask = useCallback((item, content) => call(`/api/chats/${item.chat_id}/messages`, { content, cid: crypto.randomUUID() }), [call])

  return { items, error, service, refresh, file, ask, known: !!chats, running: item => !!row(item)?.running, asking: item => !!row(item)?.needs_owner }
}

export function useImage(art, item, name) {
  const [url, setUrl] = useState(null)
  const { file } = art
  useEffect(() => {
    if (!item.version) return
    let live = true
    let made
    file(item, name).then(blob => { if (live) { made = URL.createObjectURL(blob); setUrl(made) } }).catch(() => {})
    return () => { live = false; if (made) URL.revokeObjectURL(made) }
  }, [file, item.id, item.version, name])
  return url
}

export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob)
  const link = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}
