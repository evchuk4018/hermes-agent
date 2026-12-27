import { interruptSpeech } from './speech'
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { Menu, Settings, Search, SquarePen, X, MessageCircle, ChevronLeft } from 'lucide-react'
import type { StalkerTab } from './types'
import './stalker-drawer.css'

export interface DrawerThread {
  id: string
  title: string
  preview: string
  searchable: string
  pinned: boolean
}
interface Props {
  onSettings: (dismiss: () => void) => void
  enabled: boolean
  activeTab: StalkerTab
  onSelectTab: (tab: StalkerTab) => void
  threads: DrawerThread[]
  selected: string
  onSelect: (id: string) => void
  onQuery?: (query: string) => void
  onNew?: () => void
  children: ReactNode
  onRename?: (id: string, title: string) => void
  onPin?: (id: string) => void
  onDelete?: (id: string) => void
}
interface Drag {
  id: number
  x: number
  y: number
  start: number
  width: number
  originX: number
  previousX: number
  previousTime: number
  velocity: number
  locked: boolean
}
const clamp = (x: number) => Math.max(0, Math.min(1, x))
const settleRate = 34 // critically damped angular frequency, radians per second

function MenuFrog({ size = 24 }: { size?: number }) {
  return <svg data-frog="true" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
    <path fill="currentColor" fillRule="evenodd" d="M15 7.3 C15.4 3.5 19 2.8 21 6 C22.1 8 20.9 10 21.6 11.4 C22.3 13 22.3 14.8 21.6 16.2 C20.5 18.5 18.5 19.7 16.2 20 C14.5 20.3 13 20.4 12 20.4 C10.5 20.4 9 20.3 7.8 20 C5.5 19.7 3.5 18.5 2.4 16.2 C1.7 14.8 1.7 13 2.4 11.4 C3.1 10 1.9 8 3 6 C5 2.8 8.6 3.5 9 7.3 C9.4 8 10.7 7.2 12 7.2 C13.3 7.2 14.6 8 15 7.3 Z M4.7 7.4 a1.8 1.8 0 1 0 3.6 0 a1.8 1.8 0 1 0 -3.6 0 Z M15.7 7.4 a1.8 1.8 0 1 0 3.6 0 a1.8 1.8 0 1 0 -3.6 0 Z"/>
  </svg>
}

export function StalkerChatDrawer({
  onSettings,
  enabled,
  activeTab,
  onSelectTab,
  threads,
  selected,
  onSelect,
  onNew,
  onQuery,
  children,
  onRename,
  onPin,
  onDelete
}: Props) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  useEffect(() => { onQuery?.(query) }, [query, onQuery])
  const [searching, setSearching] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const [renaming, setRenaming] = useState(false)
  const [draft, setDraft] = useState('')
  const [deleting, setDeleting] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const pane = useRef<HTMLElement>(null)
  const glass = useRef<HTMLDivElement>(null)
  const foreground = useRef<HTMLDivElement>(null)
  const menu = useRef<HTMLButtonElement>(null)
  const close = useRef<HTMLButtonElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const drag = useRef<Drag | null>(null)
  const position = useRef(0)
  const target = useRef(0)
  const frame = useRef<number | null>(null)
  const ignoreClickUntil = useRef(0)
  const focusOnOpen = useRef(false)
  const hold = useRef<{ id: string; x: number; y: number; timer: number } | null>(null)
  const heldRow = useRef<string | null>(null)
  function cancelHold() {
    if (hold.current) window.clearTimeout(hold.current.timer)
    hold.current = null
  }
  function showActions(id: string) {
    setEditing(id)
    setRenaming(false)
    setDeleting(false)
  }
  function startSearch() {
    setSearching(true)
    requestAnimationFrame(() => search.current?.focus())
  }
  function stopSearch() {
    setSearching(false)
    setQuery('')
  }
  const actual = enabled && open

  // Keep the spring off the inherited styles of the conversation. Fade in
  // one fixed glass layer and let the content trail it by a quarter turn.
  function paint(value: number) {
    position.current = clamp(value)
    const progress = clamp((position.current - .25) / .65)
    if (glass.current) glass.current.style.opacity = String(clamp(position.current / .65))
    if (foreground.current) {
      foreground.current.style.opacity = String(progress)
      foreground.current.style.transform = progress === 1 ? 'none' : 'translateX(' + ((progress - 1) * 56) + 'px)'
    }
  }
  function stopAnimation() {
    if (frame.current !== null) cancelAnimationFrame(frame.current)
    frame.current = null
    root.current?.removeAttribute('data-settling')
  }
  function resetDrawer() {
    setQuery('')
    setSearching(false)
    cancelHold()
    heldRow.current = null
    setEditing(null)
    setRenaming(false)
    setDeleting(false)
  }
  function complete(next: number) {
    paint(next)
    stopAnimation()
    if (next === 0) resetDrawer()
  }
  function settle(next: number, velocity = 0) {
    stopAnimation()
    const from = position.current
    target.current = next
    if (next === 1) interruptSpeech()
    setOpen(next === 1)
    root.current?.removeAttribute('data-dragging')
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || Math.abs(next - from) < 0.001) {
      complete(next)
      return
    }
    root.current?.setAttribute('data-settling', 'true')
    // Analytic critically damped spring. Carries the finger's release velocity
    // into the animation and starts at its current painted position, even if
    // another gesture interrupted a previous spring. No frame-dependent drift.
    const initial = from - next
    const rate = settleRate
    const v = Math.max(-4.5, Math.min(4.5, velocity))
    const slope = v + rate * initial
    const started = performance.now()
    function tick(now: number) {
      const t = (now - started) / 1000
      const decay = Math.exp(-rate * t)
      const offset = (initial + slope * t) * decay
      const speed = (slope - rate * (initial + slope * t)) * decay
      paint(next + offset)
      if ((Math.abs(offset) < 0.004 && Math.abs(speed) < 0.09) || t > 0.34) complete(next)
      else frame.current = requestAnimationFrame(tick)
    }
    frame.current = requestAnimationFrame(tick)
  }
  function dismiss() {
    settle(0)
  }
  useEffect(() => {
    if (!enabled) {
      target.current = 0
      gesture.current?.abort()
      drag.current = null
      root.current?.removeAttribute('data-dragging')
      setOpen(false)
      complete(0)
    }
  }, [enabled])
  useEffect(() => () => { stopAnimation(); cancelHold() }, [])
  useEffect(() => {
    if (!actual) return
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        dismiss()
        requestAnimationFrame(() => menu.current?.focus({ preventScroll: true }))
      }
    }
    window.addEventListener('keydown', handler)
    if (focusOnOpen.current) close.current?.focus({ preventScroll: true })
    focusOnOpen.current = false
    return () => window.removeEventListener('keydown', handler)
  }, [actual])
  // Chrome can swallow the next tap as a fling-cancel after a horizontal
  // swipe. Only claim touchmove after direction lock. Leave native vertical
  // scrolling alone and avoid a non-passive listener on ordinary feed touches.
  const gesture = useRef<AbortController | null>(null)
  useEffect(() => () => gesture.current?.abort(), [])
  function pointerDown(e: PointerEvent<HTMLDivElement>) {
    if (!enabled || e.pointerType !== 'touch' || !e.isPrimary) return
    const el = e.target as HTMLElement
    if (
      el.closest('input,textarea,a,select,pre,code,table,.stalker-table-scroll,[contenteditable=true]') ||
      (el.closest('button') && !(position.current > 0 && el.closest('.stalker-drawer-thread'))) ||
      window.getSelection()?.toString()
    )
      return
    const x = e.clientX - (root.current?.getBoundingClientRect().left ?? 0)
    if (position.current < 0.015 && x > 24) return
    gesture.current?.abort()
    gesture.current = new AbortController()
    e.currentTarget.addEventListener('touchmove', event => {
      if (drag.current?.locked && event.cancelable) event.preventDefault()
    }, { passive: false, signal: gesture.current.signal })
    drag.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      width: pane.current?.offsetWidth || 320,
      start: position.current,
      originX: e.clientX,
      previousX: e.clientX,
      previousTime: performance.now(),
      velocity: 0,
      locked: false
    }
  }
  function pointerMove(e: PointerEvent<HTMLDivElement>) {
    if (hold.current && Math.hypot(e.clientX - hold.current.x, e.clientY - hold.current.y) > 7) cancelHold()
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y
    const now = performance.now()
    const elapsed = Math.max(1, now - d.previousTime)
    const width = d.width
    const instant = ((e.clientX - d.previousX) / width) * (1000 / elapsed)
    // A time-weighted low-pass on recent samples, not average velocity over
    // the whole gesture. Slow drags followed by a flick still flick naturally.
    const alpha = 1 - Math.exp(-elapsed / 25)
    d.velocity += (instant - d.velocity) * alpha
    d.previousX = e.clientX
    d.previousTime = now
    if (!d.locked) {
      if (Math.abs(dy) > 7 && Math.abs(dy) > Math.abs(dx)) {
        gesture.current?.abort()
        drag.current = null
        return
      }
      if (Math.abs(dx) < 7 || Math.abs(dx) < Math.abs(dy) * 1.15) return
      if ((position.current < 0.001 && dx < 0) || (position.current > 0.999 && dx > 0)) {
        gesture.current?.abort()
        drag.current = null
        return
      }
      d.locked = true
      if (frame.current !== null) {
        // Interrupt an in-flight settle at its visible position, not its
        // logical target. A rapid reverse gesture must never snap to an end.
        d.start = position.current
        d.originX = e.clientX
        stopAnimation()
      }
      root.current?.setAttribute('data-dragging', 'true')
      e.currentTarget.setPointerCapture(e.pointerId)
    }
    paint(d.start + (e.clientX - d.originX) / width)
  }
  function finish(e: PointerEvent<HTMLDivElement>, cancel = false) {
    cancelHold()
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    gesture.current?.abort()
    drag.current = null
    if (!d.locked) {
      // A long press inserts action buttons under the finger. Some touch
      // browsers retarget the release's synthetic click to one of them.
      // Suppress that single click, not the next deliberate tap.
      if (heldRow.current) {
        heldRow.current = null
        ignoreClickUntil.current = performance.now() + 110
      }
      return
    }
    ignoreClickUntil.current = performance.now() + 50
    if (cancel) {
      settle(target.current)
      return
    }
    const velocity = performance.now() - d.previousTime > 90 ? 0 : d.velocity
    const projection = position.current + velocity * 0.105
    const next = clamp(projection) >= 0.5 ? 1 : 0
    focusOnOpen.current = false
    settle(next, velocity)
  }
  const matched = threads.filter(
    t =>
      onQuery !== undefined || !query.trim() || [t.title, t.preview, t.searchable].join(' ').toLowerCase().includes(query.trim().toLowerCase())
  )
  const rows = (list: DrawerThread[]) =>
    list.map(t => (
      <div className="stalker-drawer-row" key={t.id} data-selected={t.id === selected}>
        <button
          className="stalker-drawer-thread"
          aria-haspopup={onRename || onPin || onDelete ? 'menu' : undefined}
          onPointerDown={e => {
            heldRow.current = null
            if (!(onRename || onPin || onDelete) || e.button !== 0) return
            cancelHold()
            hold.current = {
              id: t.id, x: e.clientX, y: e.clientY,
              timer: window.setTimeout(() => {
                heldRow.current = t.id
                hold.current = null
                showActions(t.id)
              }, 470)
            }
          }}
          onContextMenu={e => {
            if (!(onRename || onPin || onDelete)) return
            e.preventDefault()
            if (hold.current?.id === t.id) heldRow.current = t.id
            cancelHold()
            showActions(t.id)
          }}
          onKeyDown={e => {
            if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) {
              e.preventDefault()
              showActions(t.id)
            }
          }}
          onClick={() => {
            if (heldRow.current === t.id) { heldRow.current = null; return }
            onSelect(t.id)
            dismiss()
          }}
        >
          <span>{t.title}</span>
        </button>
        {editing === t.id && (
          <div className="stalker-drawer-actions">
            {renaming ? (
              <form
                onSubmit={e => {
                  e.preventDefault()
                  if (draft.trim()) onRename?.(t.id, draft.trim())
                  setEditing(null)
                  setRenaming(false)
                }}
              >
                <input
                  aria-label="Chat title"
                  autoFocus
                  value={draft}
                  onChange={e => setDraft(e.target.value)}
                  maxLength={100}
                />
                <button type="submit">Save</button>
                <button type="button" onClick={() => setRenaming(false)}>
                  Cancel
                </button>
              </form>
            ) : deleting ? (
              <>
                <p>Delete this chat permanently?</p>
                <button
                  onClick={() => {
                    onDelete?.(t.id)
                    setEditing(null)
                    setDeleting(false)
                  }}
                >
                  Delete chat
                </button>
                <button onClick={() => setDeleting(false)}>Cancel</button>
              </>
            ) : (
              <>
                {onRename && (
                  <button
                    onClick={() => {
                      setDraft(t.title)
                      setRenaming(true)
                    }}
                  >
                    Rename
                  </button>
                )}
                {onPin && (
                  <button
                    onClick={() => {
                      onPin(t.id)
                      setEditing(null)
                    }}
                  >
                    {t.pinned ? 'Unpin' : 'Pin'}
                  </button>
                )}
                {onDelete && <button onClick={() => setDeleting(true)}>Delete</button>}
              </>
            )}
          </div>
        )}
      </div>
    ))
  return (
    <div
      className="stalker-drawer-root"
      ref={root}
      data-drawer-open={actual}
      onPointerDown={pointerDown}
      onPointerMove={pointerMove}
      onPointerUp={e => finish(e)}
      onPointerCancel={e => finish(e, true)}
      onLostPointerCapture={e => {
        // Native touch initially auto-captures its hit child. Promoting
        // capture to the root emits lostpointercapture on that child; only an
        // actual loss by the root means our drag has been interrupted.
        if (e.target === e.currentTarget) finish(e, true)
      }}
      onClickCapture={e => {
        if (performance.now() < ignoreClickUntil.current) {
          e.preventDefault()
          e.stopPropagation()
        }
      }}
    >
      <aside className="stalker-drawer" ref={pane} aria-label="Chat history" aria-hidden={!actual} inert={!actual} data-searching={searching}>
        <div ref={foreground} className="stalker-drawer-content">
          {searching ? (
            <div className="stalker-drawer-search">
              <button aria-label="Back from chat search" onClick={stopSearch}><ChevronLeft size={22}/></button>
              <Search size={18} />
              <input
                ref={search}
                placeholder="Search chats"
                aria-label="Search chats"
                value={query}
                onChange={e => setQuery(e.target.value)}
              />
              {query && (
                <button aria-label="Clear search" onClick={() => { setQuery(''); search.current?.focus() }}>
                  <X size={16} />
                </button>
              )}
            </div>
          ) : (
            <nav className="stalker-drawer-destinations" aria-label="Menu destinations">
              <button className="stalker-drawer-destination" data-selected={activeTab === 'chat'} onClick={() => { onSelectTab('chat'); dismiss() }}>
                <MessageCircle size={25} strokeWidth={2.1} /><span>Chat</span>
              </button>
              <button className="stalker-drawer-destination" data-selected={activeTab === 'agent'} onClick={() => { onSelectTab('agent'); dismiss() }}>
                <MenuFrog size={27}/><span>Agent</span>
              </button>
            </nav>
          )}
          <div className="stalker-drawer-list">
            {matched.some(t => t.pinned) && (
              <>
                <h3>Pinned</h3>
                {rows(matched.filter(t => t.pinned))}
              </>
            )}
            <h3>Chats</h3>
            {rows(matched.filter(t => !t.pinned))}
            {!matched.length && <p className="stalker-drawer-empty">{query ? 'No matching chats' : 'No chats yet'}</p>}
          </div>
          <footer className="stalker-drawer-footer">
            {onNew && <button className="stalker-drawer-new" onClick={() => { onNew(); dismiss() }} aria-label="New chat">
              <SquarePen size={21} strokeWidth={2.3}/><span>New</span>
            </button>}
            <div className="stalker-drawer-footer-tools">
              <button className="stalker-drawer-icon" aria-label="Settings" aria-haspopup="dialog" onClick={() => onSettings(dismiss)}><Settings size={22}/></button>
              <button className="stalker-drawer-icon" aria-label="Search chats" onClick={startSearch}><Search size={23}/></button>
              <button className="stalker-drawer-close" aria-label="Close chat history" ref={close} onClick={e => {
                dismiss()
                if (e.detail === 0) requestAnimationFrame(() => menu.current?.focus({ preventScroll: true }))
              }}><MenuFrog size={20}/></button>
            </div>
          </footer>
        </div>
      </aside>
      <div className="stalker-drawer-stage" inert={actual}>
        {enabled && (
          <header className="stalker-chat-header">
            <button
              ref={menu}
              className="stalker-drawer-icon"
              aria-label="Open chat history"
              aria-expanded={actual}
              onClick={e => {
                // Keyboard/assistive activation has no pointer click count.
                // Touch opens leave the close control unfocused and clean.
                focusOnOpen.current = e.detail === 0
                settle(1)
              }}
            >
              <Menu size={21} />
            </button>
            {activeTab === 'chat' && <span>Chat</span>}
          </header>
        )}
        {children}
      </div>
      <div
        ref={glass}
        className="stalker-drawer-shade"
        aria-hidden="true"
        onClick={() => {
          dismiss()
          requestAnimationFrame(() => menu.current?.focus({ preventScroll: true }))
        }}
      />
    </div>
  )
}
