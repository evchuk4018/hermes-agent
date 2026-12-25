import { useEffect, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from 'react'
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
  t: number
  locked: boolean
}
const clamp = (x: number) => Math.max(0, Math.min(1, x))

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
  const [dragProgress, setDragProgress] = useState<number | null>(null)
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
  const actual = enabled && open
  const progress = enabled ? (dragProgress ?? (open ? 1 : 0)) : 0
  function dismiss() {
    setOpen(false)
    setQuery('')
    setEditing(null)
    setRenaming(false)
    setDeleting(false)
    setDragProgress(null)
  }
  useEffect(() => {
    if (!enabled) {
      dismiss()
      drag.current = null
    }
  }, [enabled])
  useEffect(() => {
    if (!actual) return
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        dismiss()
        menu.current?.focus()
      }
    }
    window.addEventListener('keydown', handler)
    close.current?.focus({ preventScroll: true })
    return () => window.removeEventListener('keydown', handler)
  }, [actual])
  function pointerDown(e: PointerEvent<HTMLDivElement>) {
    if (!enabled || e.pointerType !== 'touch' || !e.isPrimary) return
    const el = e.target as HTMLElement
    if (
      el.closest('input,textarea,a,select,pre,code,table,.stalker-table-scroll,[contenteditable=true]') ||
      (el.closest('button') && !(actual && el.closest('.stalker-drawer-thread'))) ||
      window.getSelection()?.toString()
    )
      return
    const x = e.clientX - (root.current?.getBoundingClientRect().left ?? 0)
    if (!actual && x > 24) return
    drag.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      start: actual ? 1 : 0,
      t: performance.now(),
      locked: false
    }
  }
  function pointerMove(e: PointerEvent<HTMLDivElement>) {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y
    if (!d.locked) {
      if (Math.abs(dy) > 9 && Math.abs(dy) > Math.abs(dx)) {
        drag.current = null
        return
      }
      if (Math.abs(dx) < 10 || Math.abs(dx) < Math.abs(dy) * 1.15) return
      if ((d.start === 0 && dx < 0) || (d.start === 1 && dx > 0)) {
        drag.current = null
        return
      }
      d.locked = true
      e.currentTarget.setPointerCapture(e.pointerId)
    }
    setDragProgress(clamp(d.start + dx / (pane.current?.offsetWidth || 320)))
  }
  function finish(e: PointerEvent<HTMLDivElement>, cancel = false) {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    drag.current = null
    if (d.locked && !cancel) {
      const dx = e.clientX - d.x
      const w = pane.current?.offsetWidth || 320
      const velocity = dx / Math.max(1, performance.now() - d.t)
      const next = d.start === 0 ? dx > w * 0.32 || velocity > 0.5 : !(dx < -w * 0.32 || velocity < -0.5)
      if (next) setOpen(true)
      else dismiss()
    }
    setDragProgress(null)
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
      data-dragging={dragProgress !== null}
      data-drawer-open={actual}
      style={{ '--drawer-progress': progress } as CSSProperties}
      onPointerDown={pointerDown}
      onPointerMove={pointerMove}
      onPointerUp={e => finish(e)}
      onPointerCancel={e => finish(e, true)}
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
              onClick={() => setOpen(true)}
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
