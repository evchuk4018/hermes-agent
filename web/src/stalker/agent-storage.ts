import { createTasks, labels, type Task, type EventEntry } from './activity'
import { isAttachment, parseThread, type HistoryThread } from './chat-history'
import type { StalkerAttachment } from './types'

export const AGENT_KEY = 'stalker-agent-v1'
export const ACTIVITY_KEY = 'stalker-activity-v1'

export interface Draft {
  text: string
  files: StalkerAttachment[]
}
export interface ActivitySnapshot {
  tasks: Task[]
  drafts: Record<string, Draft>
}

export function saveLocal(key: typeof AGENT_KEY | typeof ACTIVITY_KEY, data: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(data))
  } catch {
    // Keep the mounted session usable when storage is disabled or full.
  }
}

export function loadAgent(): (HistoryThread & { unread: boolean }) | undefined {
  try {
    const saved = JSON.parse(localStorage.getItem(AGENT_KEY) ?? 'null')
    const thread = parseThread(saved)
    if (!thread || thread.id !== 'fixture-agent' || !['fixture-flash', 'fixture-think'].includes(thread.modelId)) return
    if (
      !thread.messages.length ||
      thread.messages.some(
        m =>
          !(m.id === 'studio-finding' || /^fixture-agent-msg-\d{1,12}$/.test(m.id)) ||
          (m.taskId !== undefined && m.taskId !== 'agenda' && m.taskId !== 'studio') ||
          m.sources?.some(s => !/^https?:\/\//i.test(s.url))
      )
    )
      return
    return { ...thread, unread: saved.unread === true }
  } catch {
    return
  }
}

function validEvent(entry: EventEntry) {
  return (
    entry &&
    typeof entry.text === 'string' &&
    Number.isFinite(entry.date) &&
    Math.abs(entry.date) <= 8.64e15 &&
    typeof entry.status === 'string' &&
    Object.hasOwn(labels, entry.status)
  )
}
export function loadActivity(): ActivitySnapshot {
  const tasks = createTasks()
  const fallback = { tasks, drafts: {} }
  try {
    const saved = JSON.parse(localStorage.getItem(ACTIVITY_KEY) ?? 'null') as ActivitySnapshot | null
    if (
      !saved ||
      !Array.isArray(saved.tasks) ||
      saved.tasks.length !== tasks.length ||
      !saved.drafts ||
      typeof saved.drafts !== 'object' ||
      Array.isArray(saved.drafts)
    )
      return fallback
    const drafts: Record<string, Draft> = {}
    for (const [id, d] of Object.entries(saved.drafts)) {
      if (
        !tasks.some(t => t.id === id) ||
        !d ||
        typeof d.text !== 'string' ||
        !Array.isArray(d.files) ||
        !d.files.every(isAttachment)
      )
        return fallback
      drafts[id] = d
    }
    // Titles, evidence and icon IDs always come from the bundled fixtures.
    const restored: Task[] = []
    for (const task of tasks) {
      const events = saved.tasks.find(t => t?.id === task.id)?.events
      if (!Array.isArray(events) || events.length < 2 || !events.every(validEvent)) return fallback
      restored.push({ ...task, events })
    }
    return { tasks: restored, drafts }
  } catch {
    return fallback
  }
}
