import { ACTIVITY_KEY, loadActivity, saveLocal, type Draft } from './agent-storage'
import { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import {
  Activity,
  BookOpen,
  CalendarDays,
  Camera,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Coffee,
  Ellipsis,
  FileText,
  Footprints,
  House,
  Notebook,
  Palette,
  Printer,
  X
} from 'lucide-react'
import { advance, current, labels, transitions, type Action, type Task } from './activity'
import { StalkerComposer } from './StalkerComposer'
import './stalker-activity.css'

const icons: Record<string, typeof Activity> = {
  agenda: CalendarDays,
  studio: House,
  supplies: Palette,
  prints: Printer,
  route: Footprints,
  coffee: Coffee,
  photo: Camera,
  reading: BookOpen,
  cover: Notebook,
  schedule: CalendarDays,
  kit: Palette
}
function Icon({ task }: { task: Task }) {
  const TaskIcon = icons[task.id]
  return (
    <span className="activity-icon" aria-hidden>
      <TaskIcon size={23} strokeWidth={1.65} />
    </span>
  )
}
function Mascot() {
  const id = useId()
  return (
    <svg className="activity-frog" viewBox="0 0 140 120" aria-hidden>
      <defs>
        <radialGradient id={id + 'lime'} cx="47%" cy="44%" r="63%">
          <stop stopColor="#b8da0e" />
          <stop offset=".65" stopColor="#b1d10b" />
          <stop offset=".9" stopColor="#a3bf09" />
          <stop offset="1" stopColor="#98b508" />
        </radialGradient>
        <radialGradient id={id + 'light'}>
          <stop stopColor="#fffedb" stopOpacity=".74" />
          <stop offset="1" stopColor="#fffedb" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={id + 'silk'} x2="0" y2="1">
          <stop stopColor="#29282b" />
          <stop offset="1" stopColor="#161518" />
        </linearGradient>
      </defs>
      <path
        fill={`url(#${id}lime)`}
        d="M19 34C15 8 39 -3 55 12C60 17 63 22 70 22S80 16 85 11C101 -3 124 10 120 32C118 43 133 44 133 66C133 92 112 108 90 108H48C22 108 6 88 6 67C6 47 20 45 19 34Z"
      />
      <g fill={`url(#${id}light)`}>
        <ellipse cx="30" cy="15" rx="13" ry="9" transform="rotate(-34 30 15)" />
        <ellipse cx="81" cy="25" rx="13" ry="10" />
        <ellipse cx="44" cy="47" rx="34" ry="10" transform="rotate(-11 44 47)" opacity=".65" />
        <ellipse cx="30" cy="48" rx="13" ry="6" transform="rotate(23 30 48)" opacity=".55" />
      </g>
      <circle cx="40" cy="26.5" r="10.8" fill="#ffffed" />
      <circle cx="42" cy="26.5" r="9" fill="#161618" />
      <circle cx="99" cy="26.5" r="16" fill="#ffffe8" />
      <circle cx="96.5" cy="26.5" r="9" fill="#181818" />
      <g fill="none" stroke="#202013" strokeWidth="3.8">
        <circle cx="99" cy="26.5" r="14" />
        <path d="M112 32C115 47 120 53 134 56" strokeLinecap="round" />
      </g>
      <path
        fill={`url(#${id}silk)`}
        d="M69 101Q70 99 74 97L94 89Q101 87 101 94V111Q101 117 95 115L74 107Q70 106 69 103Q68 106 64 107L44 115Q37 117 37 111V94Q37 87 44 89L64 97Q68 98 69 101Z"
      />
      <circle cx="69" cy="102" r="2.5" fill="#19191b" />
    </svg>
  )
}
interface ActivityState {
  tasks: Task[]
  open: (id?: string) => void
  change: (id: string, action: Action | 'Reply', text?: string) => void
}
const Context = createContext<ActivityState | null>(null)
export function AgentHeader() {
  const activity = useContext(Context)
  return (
    <button className="stalker-drawer-icon" aria-label="Open Activity" onClick={() => activity?.open()}>
      <Activity size={21} />
    </button>
  )
}
export function TaskReference({ id }: { id: string }) {
  const activity = useContext(Context)
  const task = activity?.tasks.find(t => t.id === id)
  if (!activity || !task) return null
  const { status, date } = current(task)
  const review = task.events[1].status === 'approval'
  return (
    <div className={review ? 'agent-reference decision-card' : 'agent-reference'}>
      <button onClick={() => activity.open(id)}>
        <Icon task={task} />
        <span>
          {task.title}
          <small>
            Demo · {labels[status]} ·{' '}
            {review
              ? new Date(date).toLocaleTimeString(undefined, {
                  hour: 'numeric',
                  minute: '2-digit'
                })
              : stamp(date)}
          </small>
        </span>
        {review && <ChevronRight size={17} aria-hidden />}
      </button>
      {review && <Decision task={task} />}
    </div>
  )
}
function stamp(date: number) {
  return new Date(date).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit'
  })
}
function Decision({ task }: { task: Task }) {
  const { change } = useContext(Context)!
  const { status } = current(task)
  const pending = status === 'approval'
  const approved = status === 'completed'
  const rail = useRef<HTMLDivElement>(null)
  const restoreFocus = useRef(false)
  const submitted = useRef(false)
  const [fading, setFading] = useState(false)
  const description = useId()
  useLayoutEffect(() => {
    if (!pending && restoreFocus.current) {
      rail.current?.focus({ preventScroll: true })
      restoreFocus.current = false
    }
  }, [pending])
  function decide(action: 'Approve' | 'Reject') {
    if (submitted.current) return
    if (action === 'Reject' && !window.confirm('Reject this demo change? The original agenda will stay in place.'))
      return
    submitted.current = true
    setFading(!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
    restoreFocus.current = rail.current?.contains(document.activeElement) ?? false
    change(task.id, action)
  }
  return (
    <>
      <p id={description}>{task.events[1].text}</p>
      <div
        className="activity-actions decision-rail"
        data-decision={pending ? 'pending' : approved ? 'approved' : 'rejected'}
        ref={rail}
        tabIndex={-1}
        role="group"
        aria-label="Demo decision"
      >
        <i className="decision-glass reject-glass" aria-hidden />
        <i className="decision-glass approve-glass" aria-hidden />
        {(pending || fading) &&
          (['Reject', 'Approve'] as const).map(action => {
            const Mark = action === 'Approve' ? Check : X
            const label = (
              <>
                <Mark size={action === 'Approve' ? 18 : 17} aria-hidden /> {action}
              </>
            )
            return pending ? (
              <button key={action} aria-describedby={description} onClick={() => decide(action)}>
                {label}
              </button>
            ) : (
              <span key={action} className="decision-outgoing" aria-hidden onAnimationEnd={() => setFading(false)}>
                {label}
              </span>
            )
          })}
        <span role="status">
          {!pending &&
            (approved ? (
              <>
                <Check size={18} aria-hidden /> Approved · Demo only
              </>
            ) : (
              <>
                <X size={17} aria-hidden /> Rejected · No changes
              </>
            ))}
        </span>
      </div>
    </>
  )
}
function Actions({ task }: { task: Task }) {
  const activity = useContext(Context)!
  const choices = Object.keys(transitions[current(task).status]) as Action[]
  return choices.length ? (
    choices.map(action => (
      <button
        key={action}
        onClick={() => {
          if (
            action === 'Cancel' &&
            !window.confirm(action + ' this demo task? This ends the task without making any changes.')
          )
            return
          activity.change(task.id, action)
        }}
      >
        {action}
      </button>
    ))
  ) : (
    <small>Task finished. You can still add a note.</small>
  )
}
function Detail({
  task,
  draft,
  update,
  active
}: {
  active: boolean
  task: Task
  draft: Draft
  update: (d: Draft) => void
}) {
  const { change } = useContext(Context)!
  const [listening, setListening] = useState(false)
  const [menu, setMenu] = useState(false)
  useEffect(() => {
    if (!active) {
      setMenu(false)
      setListening(false)
    }
  }, [active])
  const scroll = useRef<HTMLDivElement>(null)
  const { status } = current(task)
  const review = task.events[1].status === 'approval'
  const last = task.events.length - 1
  const decisionAdded = review && last > 1 && task.events[last - 1].status !== status
  useLayoutEffect(() => {
    if (last > 1 && scroll.current && !decisionAdded) scroll.current.scrollTop = scroll.current.scrollHeight
  }, [last, decisionAdded])
  return (
    <>
      <button className="activity-right" aria-label="Task options" aria-expanded={menu} onClick={() => setMenu(!menu)}>
        <Ellipsis />
      </button>
      {menu && (
        <div className="activity-options" onClick={() => setMenu(false)}>
          {review ? (
            <button
              onClick={() => {
                if (scroll.current) scroll.current.scrollTop = 0
                scroll.current?.querySelector<HTMLElement>('.decision-rail')?.focus({ preventScroll: true })
              }}
            >
              Review decision
            </button>
          ) : (
            <Actions task={task} />
          )}
        </div>
      )}
      <div className="activity-progress" ref={scroll} onClick={() => setMenu(false)}>
        <h2>{task.title}</h2>
        <div className="activity-status" role="status" data-status={status}>
          {labels[status]}
        </div>
        {review ? (
          <div className="decision-card">
            <Decision task={task} />
          </div>
        ) : (
          <p>{task.events[1].text}</p>
        )}
        <h3>Progress</h3>
        <ol>
          {task.events.map((entry, index) => (
            <li key={index}>
              {['approval', 'failed', 'input'].includes(entry.status) ? (
                <CircleAlert size={20} data-status={entry.status} />
              ) : (
                <Check size={20} />
              )}
              {index === 1 ? labels[entry.status] : entry.text}
              {index === 1 && <small>{task.evidence}</small>}
              <time>
                {stamp(entry.date)}
                {index === 0 ? ' · Demo' : ''}
              </time>
            </li>
          ))}
        </ol>
        <a download={task.id + '-demo.txt'} href={'data:text/plain;charset=utf-8,' + encodeURIComponent(task.evidence)}>
          <FileText size={17} />
          Demo notes · TXT
        </a>
        {!review && (
          <div className="activity-actions">
            <Actions task={task} />
          </div>
        )}
      </div>
      <StalkerComposer
        placeholder="Reply to Agent"
        value={draft.text}
        onValueChange={text => update({ ...draft, text })}
        attachments={draft.files}
        onAttach={files =>
          update({
            ...draft,
            files: [
              ...draft.files,
              ...files.map((f, i) => ({ id: Date.now() + '-' + i, name: f.name, sizeBytes: f.size, kind: f.type }))
            ]
          })
        }
        onRemoveAttachment={id => update({ ...draft, files: draft.files.filter(f => f.id !== id) })}
        voiceState={listening ? 'listening' : 'idle'}
        onVoiceStart={() => setListening(true)}
        onVoiceCancel={() => setListening(false)}
        onSend={({ text, attachments }) => {
          const content = [text, ...attachments.map(a => 'Demo attachment · ' + a.name)].join('\n')
          if (!content.trim()) return
          change(task.id, 'Reply', content)
          update({ text: '', files: [] })
        }}
      />
    </>
  )
}

export function ActivityLayer({ children, active }: { children: ReactNode; active: boolean }) {
  const [initial] = useState(loadActivity)
  const [tasks, setTasks] = useState(initial.tasks)
  const [visible, setVisible] = useState(false)
  const [selected, setSelected] = useState('')
  const [detail, setDetail] = useState(false)
  const [menu, setMenu] = useState(false)
  const [filter, setFilter] = useState(false)
  const [drafts, setDrafts] = useState(initial.drafts)
  useEffect(() => {
    saveLocal(ACTIVITY_KEY, { tasks, drafts })
  }, [tasks, drafts])
  const closeRef = useRef<HTMLButtonElement>(null)
  const backRef = useRef<HTMLButtonElement>(null)
  const trigger = useRef<HTMLElement | null>(null)
  const rows = useRef<HTMLDivElement>(null)
  const task = tasks.find(t => t.id === selected)
  function open(id?: string) {
    if (!visible) trigger.current = document.activeElement as HTMLElement
    if (id) setSelected(id)
    setDetail(!!id)
    setMenu(false)
    setVisible(true)
  }
  function back() {
    if (menu) setMenu(false)
    else if (detail) setDetail(false)
    else setVisible(false)
  }
  useLayoutEffect(() => {
    if (!visible) {
      if (active) trigger.current?.focus({ preventScroll: true })
      trigger.current = null
      return
    }
    if (detail) backRef.current?.focus({ preventScroll: true })
    else
      (rows.current?.querySelector<HTMLButtonElement>('[aria-current="true"]') ?? closeRef.current)?.focus({
        preventScroll: true
      })
  }, [visible, detail])
  useEffect(() => {
    if (!active) {
      setVisible(false)
      setDetail(false)
    }
  }, [active])
  function change(id: string, action: Action | 'Reply', text?: string) {
    const now = Date.now()
    setTasks(old => old.map(t => (t.id === id ? advance(t, action, now, text) : t)))
  }
  const displayed = tasks.filter(t => !filter || ['approval', 'input'].includes(current(t).status))
  return (
    <Context.Provider value={{ tasks, open, change }}>
      <div style={{ display: 'contents' }} inert={visible}>
        {children}
      </div>
      {active && (
        <>
          <span className="agent-name">
            Agent<small>Demo</small>
          </span>
          <Mascot />
        </>
      )}
      <section
        className="activity"
        role="dialog"
        aria-modal="true"
        aria-label="Demo activity"
        inert={!visible}
        data-open={visible}
        data-detail={detail}
        onKeyDown={e => {
          if (e.key === 'Escape') back()
        }}
      >
        <div className="activity-list" inert={detail}>
          <header>
            <button
              ref={closeRef}
              aria-label="Close Activity"
              onClick={() => {
                setVisible(false)
                setMenu(false)
              }}
            >
              <X />
            </button>
            <span />
            <button aria-label="Activity options" aria-expanded={menu} onClick={() => setMenu(!menu)}>
              <Ellipsis />
            </button>
          </header>
          {menu && (
            <div className="activity-options">
              <button
                onClick={() => {
                  setFilter(!filter)
                  setMenu(false)
                  if (rows.current) rows.current.scrollTop = 0
                }}
              >
                {filter ? 'Show all tasks' : 'Needs attention only'}
              </button>
            </div>
          )}
          <div className="activity-rows" ref={rows} onScroll={() => setMenu(false)}>
            {filter && <h2>Needs attention</h2>}
            {!displayed.length && <p>No tasks need attention.</p>}
            {displayed.map(t => {
              const { status, text } = current(t)
              return (
                <button key={t.id} className="activity-row" aria-current={selected === t.id} onClick={() => open(t.id)}>
                  <span>
                    <strong>{t.title}</strong>
                    <span className="activity-summary">
                      <span data-status={status}>{labels[status]}</span> · {text}
                    </span>
                  </span>
                  <Icon task={t} />
                </button>
              )
            })}
          </div>
        </div>
        <div className="activity-detail" inert={!detail}>
          <header>
            <button ref={backRef} aria-label="Back to Activity" onClick={back}>
              <ChevronLeft />
            </button>
            {task && <Icon task={task} />}
          </header>
          {task && (
            <Detail
              active={detail}
              key={task.id}
              task={task}
              draft={drafts[selected] ?? { text: '', files: [] }}
              update={draft => setDrafts(old => ({ ...old, [selected]: draft }))}
            />
          )}
        </div>
      </section>
    </Context.Provider>
  )
}
