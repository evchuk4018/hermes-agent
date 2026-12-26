import { ACTIVITY_KEY, loadActivity, saveLocal, type Draft } from './agent-storage'
import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import {
  Activity,
  BookOpen,
  CalendarDays,
  Camera,
  Check,
  ChevronLeft,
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
  return (
    <svg className="activity-frog" viewBox="0 0 80 64" aria-hidden>
      <path
        fill="currentColor"
        d="M5 31C9 25 5 8 17 4Q28 0 34 13Q40 11 46 13Q52 0 63 4C75 8 71 24 75 31Q84 53 60 58L53 62L44 59H36L27 62L20 58Q-4 53 5 31Z"
      />
      {[21, 59].map(x => (
        <g key={x}>
          <circle cx={x} cy="17" r="10" fill="#fff" opacity=".38" />
          <circle cx={x + 2} cy="18" r="7" fill="#121212" />
          <circle cx={x + 4} cy="15" r="2" fill="white" />
        </g>
      ))}
      <path d="M26 39Q40 45 54 39" stroke="#465604" fill="none" strokeWidth="2" strokeLinecap="round" />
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
    <>
      <span className="agent-name">
        Agent<small>Demo</small>
      </span>
      <button className="stalker-drawer-icon" aria-label="Open Activity" onClick={() => activity?.open()}>
        <Activity size={21} />
      </button>
    </>
  )
}
export function TaskReference({ id }: { id: string }) {
  const activity = useContext(Context)
  const task = activity?.tasks.find(t => t.id === id)
  if (!activity || !task) return null
  const { status, date } = current(task)
  return (
    <div className="agent-reference">
      <button onClick={() => activity.open(id)}>
        <Icon task={task} />
        <span>
          {task.title}
          <small>
            Demo · {labels[status]} · {stamp(date)}
          </small>
        </span>
      </button>
      {status === 'approval' && (
        <div className="activity-actions">
          <Actions task={task} />
        </div>
      )}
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
function Actions({ task }: { task: Task }) {
  const activity = useContext(Context)!
  const choices = Object.keys(transitions[current(task).status]) as Action[]
  return choices.length ? (
    choices.map(action => (
      <button
        key={action}
        onClick={() => {
          if (
            (action === 'Cancel' || action === 'Reject') &&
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
  const last = task.events.length - 1
  useLayoutEffect(() => {
    if (last > 1 && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight
  }, [last])
  return (
    <>
      <button className="activity-right" aria-label="Task options" aria-expanded={menu} onClick={() => setMenu(!menu)}>
        <Ellipsis />
      </button>
      {menu && (
        <div className="activity-options" onClick={() => setMenu(false)}>
          <Actions task={task} />
        </div>
      )}
      <div className="activity-progress" ref={scroll} onClick={() => setMenu(false)}>
        <h2>{task.title}</h2>
        <div className="activity-status" role="status" data-status={status}>
          {labels[status]}
        </div>
        <p>{task.events[1].text}</p>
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
        <div className="activity-actions">
          <Actions task={task} />
        </div>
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
      {active && <Mascot />}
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
            <h2>
              Agent<small>Demo{filter ? ' · Needs attention' : ''}</small>
            </h2>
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
