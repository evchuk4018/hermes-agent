import { Mascot } from './Mascot'
import { Pulse } from './preferences'
import { interruptSpeech } from './speech'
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
import { liveTasks, controlTask, scheduleReminder, type Reminder } from './live-activity'
import { StalkerComposer } from './StalkerComposer'
import { QuestionCard } from './QuestionCard'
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
  const TaskIcon = icons[task.id] ?? CalendarDays
  return (
    <span className="activity-icon" aria-hidden>
      <TaskIcon size={23} strokeWidth={1.65} />
    </span>
  )
}
interface ActivityState {
  tasks: Task[]
  live: boolean
  open: (id?: string) => void
  change: (id: string, action: Action | 'Reply', text?: string) => void
}
const Context = createContext<ActivityState | null>(null)
export function TaskReference({ id }: { id: string }) {
  const activity = useContext(Context)
  const task = activity?.tasks.find(t => t.id === id)
  if (!activity || !task) return null
  const { status, date } = current(task)
  if (!activity.live && task.events[1]?.status === 'approval') return <Decision task={task} inFeed />
  return (
    <div className="agent-reference">
      <button onClick={() => activity.open(id)}>
        <Icon task={task} />
        <span>
          {task.title}
          <small>{activity.live ? '' : 'Demo · '}{labels[status]} · {stamp(date)}</small>
        </span>
      </button>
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
function Decision({ task, inFeed = false }: { task: Task; inFeed?: boolean }) {
  const { change } = useContext(Context)!
  const { status } = current(task)
  const selected = status === 'approval' ? undefined : status === 'completed' ? 0 : 1
  return (
    <QuestionCard
      className={inFeed ? 'agent-reference decision-card' : 'decision-card'}
      prompt={task.events[1].text}
      options={['Approve', 'Reject']}
      selected={selected}
      status={labels[status]}
      onChoose={index => {
        if (index === 1 && !window.confirm('Reject this demo change? The original agenda will stay in place.'))
          return false
        change(task.id, index === 0 ? 'Approve' : 'Reject')
        return true
      }}
    />
  )
}
function Actions({ task }: { task: Task }) {
  const activity = useContext(Context)!
  const status = current(task).status
  const choices = (activity.live
    ? ({ queued: ['Pause','Cancel'], running:['Pause','Cancel'], paused:['Resume','Cancel'], failed:['Retry','Cancel'] } as Partial<Record<string, Action[]>>)[status] ?? []
    : Object.keys(transitions[status])) as Action[]
  return choices.length ? (
    choices.map(action => (
      <button
        key={action}
        onClick={() => {
          if (
            action === 'Cancel' &&
            !window.confirm(activity.live ? 'Cancel this reminder?' : action + ' this demo task? This ends the task without making any changes.')
          )
            return
          activity.change(task.id, action)
        }}
      >
        {action}
      </button>
    ))
  ) : (
    <small>{activity.live ? 'Task finished.' : 'Task finished. You can still add a note.'}</small>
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
  const { change, live } = useContext(Context)!
  const pulse = useContext(Pulse)
  const [menu, setMenu] = useState(false)
  useEffect(() => {
    if (!active) {
      setMenu(false)
    }
  }, [active])
  const scroll = useRef<HTMLDivElement>(null)
  const { status } = current(task)
  const review = !live && task.events[1]?.status === 'approval'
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
                scroll.current?.querySelector<HTMLElement>('.decision-card')?.focus({ preventScroll: true })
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
          <Decision task={task} />
        ) : (
          <p>{(live ? current(task) : task.events[1]).text}</p>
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
              {!live && index === 1 && <small>{task.evidence}</small>}
              <time>
                {stamp(entry.date)}
                {!live && index === 0 ? ' · Demo' : ''}
              </time>
            </li>
          ))}
        </ol>
        {!live && <a download={task.id + '-demo.txt'} href={'data:text/plain;charset=utf-8,' + encodeURIComponent(task.evidence)}>
          <FileText size={17} />
          Demo notes · TXT
        </a>}
        {!review && (
          <div className="activity-actions">
            <Actions task={task} />
          </div>
        )}
      </div>
      {!live && <StalkerComposer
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
        active={active}
        onSend={({ text, attachments }) => {
          const content = [text, ...attachments.map(a => 'Demo attachment · ' + a.name)].join('\n')
          if (!content.trim()) return
          pulse?.()
          change(task.id, 'Reply', content)
          update({ text: '', files: [] })
        }}
      />}
    </>
  )
}

export function ActivityLayer({ children, active, liveSession }: { children: ReactNode; active: boolean; liveSession?: string }) {
  const live = liveSession !== undefined
  const [initial] = useState(() => live ? {tasks: [],drafts:{}} : loadActivity())
  const [tasks, setTasks] = useState(initial.tasks)
  const [visible, setVisible] = useState(false)
  const [selected, setSelected] = useState('')
  const [detail, setDetail] = useState(false)
  const [menu, setMenu] = useState(false)
  const [filter, setFilter] = useState(false)
  const [drafts, setDrafts] = useState(initial.drafts)
  const [failure,setFailure] = useState('')
  const [refresh,setRefresh] = useState(0)
  const [creating,setCreating] = useState(false)
  useEffect(() => {
    if (!live) saveLocal(ACTIVITY_KEY, { tasks, drafts })
  }, [tasks, drafts,live])
  useEffect(() => {
    if (!live || !active || !visible) return
    if (!liveSession) {
      setTasks([])
      setFailure('Activity unavailable')
      return
    }
    const abort = new AbortController()
    let pending = false
    async function load() {
      if (pending) return
      pending = true
      try {
        const next = await liveTasks(liveSession!, detail ? selected : undefined, abort.signal)
        if (!abort.signal.aborted) {setTasks(next);setFailure('')}
      } catch {
        if (!abort.signal.aborted) setFailure('Activity unavailable')
      } finally { pending = false }
    }
    void load()
    const timer = window.setInterval(load,5000)
    return () => {abort.abort();clearInterval(timer)}
  },[live,liveSession,visible,active,selected,detail,refresh])
  const [pending,setPending] = useState(false)
  async function submit(spec:Reminder) {
    if (!liveSession || pending) return
    setPending(true)
    try {
      const task = await scheduleReminder(liveSession,spec)
      setCreating(false); setSelected(task.id); setDetail(true);setRefresh(n=>n+1)
    } catch {setFailure('Reminder not confirmed. Retry the same request.')}
    finally {setPending(false)}
  }
  const closeRef = useRef<HTMLButtonElement>(null)
  const backRef = useRef<HTMLButtonElement>(null)
  const trigger = useRef<HTMLElement | null>(null)
  const rows = useRef<HTMLDivElement>(null)
  const task = tasks.find(t => t.id === selected)
  function open(id?: string) {
    interruptSpeech()
    if (!visible) trigger.current = document.activeElement as HTMLElement
    if (id) setSelected(id)
    setDetail(!!id)
    setMenu(false)
    setVisible(true)
  }
  useEffect(() => {
    // A valid notification click targets this existing sheet, never a new UI.
    // Resolve only after the actual owned Agent session was provisioned.
    if (!active || !liveSession) return
    const location = new URL(window.location.href)
    const id = location.searchParams.get('activity')
    if (!id || !/^[0-9a-f]{64}$/.test(id) || location.hash !== '#agent') return
    location.searchParams.delete('activity')
    window.history.replaceState(window.history.state, '', location)
    interruptSpeech()
    setSelected(id)
    setDetail(true)
    setVisible(true)
  },[active,liveSession])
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
    if (live) {
      if (!liveSession || action === 'Reply' || pending) return
      setPending(true)
      void controlTask(liveSession,id,action).then(task => {
        setTasks(old=>old.map(t=>t.id===id ? task : t));setRefresh(n=>n+1)
      },()=>setFailure('Task change unavailable')).finally(()=>setPending(false))
      return
    }
    const now = Date.now()
    setTasks(old => old.map(t => (t.id === id ? advance(t, action, now, text) : t)))
  }
  const displayed = tasks.filter(t => !filter || ['approval', 'input'].includes(current(t).status))
  return (
    <Context.Provider value={{ tasks, open, change, live }}>
      <div style={{ display: 'contents' }} inert={visible}>
        {children}
      </div>
      {active && (
        <>
          <span className="agent-name">
            Agent{!live && <small>Demo</small>}
          </span>
          <Mascot active={!visible} open={() => open()} />
        </>
      )}
      <section
        className="activity"
        role="dialog"
        aria-modal="true"
        aria-label={live ? "Activity" : "Demo activity"}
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
              {live && liveSession && <button onClick={()=>{setCreating(true);setMenu(false)}}>New reminder</button>}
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
            {failure && <p role="status">{failure}</p>}
            {live && creating && liveSession && <ReminderForm pending={pending} onSubmit={submit} onCancel={()=>setCreating(false)} />}
            {!displayed.length && !failure && !creating && <p>{live ? 'No tasks yet.' : 'No tasks need attention.'}</p>}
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
          {live && failure && <p role="status">{failure}</p>}
          {task && (
            <Detail
              active={active && visible && detail}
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

function ReminderForm({pending,onSubmit,onCancel}:{pending:boolean;onSubmit:(spec:Reminder)=>void;onCancel:()=>void}) {
  const [id,setId] = useState(()=>globalThis.crypto.randomUUID())
  const [title,setTitle] = useState('')
  const [when,setWhen] = useState('')
  const [recur,setRecur] = useState(false)
  const [count,setCount] = useState(7)
  const zone=Intl.DateTimeFormat().resolvedOptions().timeZone
  return <form className="activity-progress" onSubmit={e=>{
    e.preventDefault()
    const dt = new Date(when)
    if (!recur && (!Number.isFinite(dt.getTime()) || dt.getTime() <= Date.now())) return
    const offset = -dt.getTimezoneOffset()
    const sign=offset<0 ? '-' : '+'
    const fmt=(number:number)=>String(number).padStart(2,'0')
    const iso = when + ':00' + sign + fmt(Math.floor(Math.abs(offset)/60)) + ':' + fmt(Math.abs(offset)%60)
    onSubmit({request_id:id,text:title,zone,...(recur?{daily:when,count}:{when:iso})})
  }}>
    <label>Reminder<input required maxLength={1000} value={title} onChange={e=>{setTitle(e.target.value);setId(crypto.randomUUID())}} /></label>
    <label><input type="checkbox" checked={recur} onChange={e=>{setRecur(e.target.checked);setWhen('');setId(crypto.randomUUID())}}/> Daily</label>
    <label>{recur?'Time':'Date and time'}<input required type={recur?'time':'datetime-local'} value={when} onChange={e=>{setWhen(e.target.value);setId(crypto.randomUUID())}} /></label>
    {recur&&<label>Occurrences<input type="number" min={1} max={90} value={count} onChange={e=>{setCount(Number(e.target.value));setId(crypto.randomUUID())}}/></label>}
    <div className="activity-actions"><button type="button" onClick={onCancel}>Cancel</button><button type="submit" disabled={pending}>Schedule</button></div>
  </form>
}
