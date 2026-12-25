import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { Menu, Search, SquarePen, X, MessageCircle, Pin } from 'lucide-react'
import './stalker-drawer.css'

export interface DrawerThread {
  id: string
  title: string
  preview: string
  searchable: string
  pinned: boolean
}
interface Props {
  enabled: boolean
  threads: DrawerThread[]
  selected: string
  onSelect: (id: string) => void
  onNew: () => void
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
  originX: number
  previousX: number
  previousTime: number
  velocity: number
  locked: boolean
}
const clamp = (x: number) => Math.max(0, Math.min(1, x))
const settleRate = 29 // critically damped angular frequency, radians per second

export function StalkerChatDrawer({
  enabled,
  threads,
  selected,
  onSelect,
  onNew,
  children,
  onRename,
  onPin,
  onDelete
}: Props) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [editing, setEditing] = useState<string | null>(null)
  const [renaming, setRenaming] = useState(false)
  const [draft, setDraft] = useState('')
  const [deleting, setDeleting] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const pane = useRef<HTMLElement>(null)
  const menu = useRef<HTMLButtonElement>(null)
  const close = useRef<HTMLButtonElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const drag = useRef<Drag | null>(null)
  const position = useRef(0)
  const target = useRef(0)
  const frame = useRef<number | null>(null)
  const ignoreClickUntil = useRef(0)
  const focusOnOpen = useRef(false)
  const actual = enabled && open

  // Only one CSS custom property changes during drag/settling. The whole chat
  // tree remains mounted and doesn't re-render for every pointer or RAF event.
  function paint(value: number) {
    position.current = clamp(value)
    root.current?.style.setProperty('--drawer-progress', String(position.current))
  }
  function stopAnimation() {
    if (frame.current !== null) cancelAnimationFrame(frame.current)
    frame.current = null
    root.current?.removeAttribute('data-settling')
  }
  function resetDrawer() {
    setQuery('')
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
      drag.current = null
      root.current?.removeAttribute('data-dragging')
      setOpen(false)
      complete(0)
    }
  }, [enabled])
  useEffect(() => () => stopAnimation(), [])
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
    drag.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      start: position.current,
      originX: e.clientX,
      previousX: e.clientX,
      previousTime: performance.now(),
      velocity: 0,
      locked: false
    }
  }
  function pointerMove(e: PointerEvent<HTMLDivElement>) {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y
    const now = performance.now()
    const elapsed = Math.max(1, now - d.previousTime)
    const width = pane.current?.offsetWidth || 320
    const instant = ((e.clientX - d.previousX) / width) * (1000 / elapsed)
    // A time-weighted low-pass on recent samples, not average velocity over
    // the whole gesture. Slow drags followed by a flick still flick naturally.
    const alpha = 1 - Math.exp(-elapsed / 25)
    d.velocity += (instant - d.velocity) * alpha
    d.previousX = e.clientX
    d.previousTime = now
    if (!d.locked) {
      if (Math.abs(dy) > 7 && Math.abs(dy) > Math.abs(dx)) {
        drag.current = null
        return
      }
      if (Math.abs(dx) < 7 || Math.abs(dx) < Math.abs(dy) * 1.15) return
      if ((position.current < 0.001 && dx < 0) || (position.current > 0.999 && dx > 0)) {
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
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    drag.current = null
    if (!d.locked) return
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
      !query.trim() || [t.title, t.preview, t.searchable].join(' ').toLowerCase().includes(query.trim().toLowerCase())
  )
  const rows = (list: DrawerThread[]) =>
    list.map(t => (
      <div className="stalker-drawer-row" key={t.id} data-selected={t.id === selected}>
        <button
          className="stalker-drawer-thread"
          onClick={() => {
            onSelect(t.id)
            dismiss()
          }}
        >
          <MessageCircle size={17} />
          <span>
            <strong>{t.title}</strong>
            {t.preview && <small>{t.preview}</small>}
          </span>
        </button>
        {(onRename || onPin || onDelete) && (
          <button
            className="stalker-drawer-more"
            aria-label={'Actions for ' + t.title}
            onClick={() => {
              setEditing(editing === t.id ? null : t.id)
              setRenaming(false)
              setDeleting(false)
            }}
          >
            ···
          </button>
        )}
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
      <aside className="stalker-drawer" ref={pane} aria-label="Chat history" aria-hidden={!actual} inert={!actual}>
        <header className="stalker-drawer-header">
          <strong>Stalker</strong>
          <button
            className="stalker-drawer-icon"
            aria-label="Close chat history"
            ref={close}
            onClick={() => {
              dismiss()
              requestAnimationFrame(() => menu.current?.focus({ preventScroll: true }))
            }}
          >
            <X size={20} />
          </button>
        </header>
        <div className="stalker-drawer-search">
          <Search size={17} />
          <input
            ref={search}
            placeholder="Search chats"
            aria-label="Search chats"
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
          {query && (
            <button
              aria-label="Clear search"
              onClick={() => {
                setQuery('')
                search.current?.focus()
              }}
            >
              <X size={16} />
            </button>
          )}
        </div>
        <div className="stalker-drawer-list">
          {matched.some(t => t.pinned) && (
            <>
              <h3>
                <Pin size={12} /> Pinned
              </h3>
              {rows(matched.filter(t => t.pinned))}
            </>
          )}
          <h3>Recents</h3>
          {rows(matched.filter(t => !t.pinned))}
          {!matched.length && <p className="stalker-drawer-empty">{query ? 'No matching chats' : 'No chats yet'}</p>}
        </div>
        <footer>
          <button
            className="stalker-drawer-new"
            onClick={() => {
              onNew()
              dismiss()
            }}
            aria-label="New chat"
          >
            <SquarePen size={20} />
          </button>
        </footer>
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
            <span>Chat</span>
          </header>
        )}
        {children}
      </div>
      <div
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
