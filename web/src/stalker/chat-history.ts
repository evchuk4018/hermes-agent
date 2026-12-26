import type { StalkerAttachment, StalkerMessage } from './types'

export const HISTORY_STORAGE_KEY = 'stalker-chat-history-v1'
const HISTORY_VERSION = 1
const DEFAULT_MODEL_ID = 'fixture-flash'

export interface HistoryThread {
  id: string
  title: string
  pinned: boolean
  updatedAt: number
  messages: StalkerMessage[]
  draft: string
  attachments: StalkerAttachment[]
  modelId: string
  scrollTop: number | null
}

export interface HistoryState {
  threads: HistoryThread[]
  selected: string
}

export interface DrawerThread {
  id: string
  title: string
  preview: string
  searchable: string
  pinned: boolean
}

function canUseLocalStorage(): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage !== null
  } catch {
    return false
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

export function isAttachment(value: unknown): value is StalkerAttachment {
  if (!isRecord(value)) return false
  if (!isString(value.id) || !isString(value.name)) return false
  if (value.sizeBytes !== undefined && !isFiniteNumber(value.sizeBytes)) {
    return false
  }
  if (value.kind !== undefined && !isString(value.kind)) return false
  return true
}

export function isQuestion(value: unknown): boolean {
  if (!isRecord(value)) return false
  const { prompt, options, selected } = value
  if (!isString(prompt) || !prompt.trim() || prompt.length > 1000) return false
  if (!Array.isArray(options) || options.length < 2 || options.length > 5) return false
  if (!options.every(option => isString(option) && option.trim() && option.length <= 160)) return false
  if (new Set(options.map(option => option.trim().toLowerCase())).size !== options.length) return false
  return selected === undefined ||
    (isFiniteNumber(selected) && Number.isInteger(selected) && selected >= 0 && selected < options.length)
}

function isMessage(value: unknown): value is StalkerMessage {
  if (!isRecord(value)) return false
  if (!isString(value.id)) return false
  if (value.role !== 'user' && value.role !== 'assistant') return false
  if (!isString(value.content)) return false
  if (value.question !== undefined && (
    value.role !== 'assistant' || value.status !== 'completed' || value.taskId !== undefined ||
    !value.content.trim() || !isQuestion(value.question)
  )) return false
  if (
    value.status !== 'generating' &&
    value.status !== 'completed' &&
    value.status !== 'error' &&
    value.status !== 'stopped'
  ) {
    return false
  }
  if (
    value.attachments !== undefined &&
    (!Array.isArray(value.attachments) || !value.attachments.every(isAttachment))
  ) {
    return false
  }
  if (
    value.sources !== undefined &&
    (!Array.isArray(value.sources) ||
      !value.sources.every(
        source =>
          isRecord(source) &&
          isString(source.id) &&
          isString(source.title) &&
          isString(source.url) &&
          isString(source.description)
      ))
  )
    return false
  if (value.streamed !== undefined && typeof value.streamed !== 'boolean') return false
  if (
    value.progress !== undefined &&
    value.progress !== 'searching' &&
    value.progress !== 'reading' &&
    value.progress !== 'ready'
  )
    return false
  return true
}

function normalizeMessage(message: StalkerMessage): StalkerMessage {
  const normalized: StalkerMessage = {
    ...message,
    status: message.status === 'generating' ? 'stopped' : message.status
  }
  if (message.status === 'generating') delete normalized.progress
  return normalized
}

export function parseThread(value: unknown): HistoryThread | null {
  if (!isRecord(value)) return null
  if (!isString(value.id) || value.id.length === 0) return null
  if (!isString(value.title)) return null
  if (typeof value.pinned !== 'boolean') return null
  if (!isFiniteNumber(value.updatedAt)) return null
  if (!Array.isArray(value.messages) || !value.messages.every(isMessage)) {
    return null
  }
  if (new Set(value.messages.map(message => message.id)).size !== value.messages.length) return null
  if (!isString(value.draft)) return null
  if (!Array.isArray(value.attachments) || !value.attachments.every(isAttachment)) {
    return null
  }
  if (!isString(value.modelId)) return null
  if (value.scrollTop !== null && value.scrollTop !== undefined && !isFiniteNumber(value.scrollTop)) {
    return null
  }
  return {
    id: value.id,
    title: value.title,
    pinned: value.pinned,
    updatedAt: value.updatedAt,
    messages: value.messages.map(normalizeMessage),
    draft: value.draft,
    attachments: value.attachments.map(attachment => ({ ...attachment })),
    modelId: value.modelId,
    scrollTop: value.scrollTop === undefined ? null : (value.scrollTop as number | null)
  }
}

export function createThread(id: string, messages: StalkerMessage[] = [], title = ''): HistoryThread {
  return {
    id,
    title,
    pinned: false,
    updatedAt: Date.now(),
    messages: messages.map(normalizeMessage),
    draft: '',
    attachments: [],
    modelId: DEFAULT_MODEL_ID,
    scrollTop: null
  }
}

export function loadHistory(): HistoryState | null {
  if (!canUseLocalStorage()) return null
  let raw: string | null
  try {
    raw = localStorage.getItem(HISTORY_STORAGE_KEY)
  } catch {
    return null
  }
  if (raw === null) return null
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    return null
  }
  if (!isRecord(parsed)) return null
  if (parsed.version !== HISTORY_VERSION) return null
  if (!Array.isArray(parsed.threads)) return null
  if (!isString(parsed.selected)) return null
  const threads: HistoryThread[] = []
  const seen = new Set<string>()
  for (const candidate of parsed.threads) {
    const thread = parseThread(candidate)
    if (!thread) return null
    if (thread.id === "fixture-agent" || seen.has(thread.id)) return null
    seen.add(thread.id)
    threads.push(thread)
  }
  if (!seen.has(parsed.selected)) return null
  return { threads, selected: parsed.selected }
}

export function saveHistory(state: HistoryState): void {
  if (!canUseLocalStorage()) return
  try {
    localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify({ version: HISTORY_VERSION, ...state }))
  } catch {
    // Storage may be unavailable, disabled, or full.
  }
}

function truncate(value: string, max: number): string {
  const compact = value.replace(/\s+/g, ' ').trim()
  if (compact.length <= max) return compact
  return `${compact.slice(0, max - 1).trimEnd()}…`
}

function firstUserMessage(messages: StalkerMessage[]): string {
  for (const message of messages) {
    if (message.role !== 'user') continue
    const text = message.content.replace(/\s+/g, ' ').trim()
    if (text.length > 0) return text
  }
  return ''
}

function lastMessagePreview(messages: StalkerMessage[]): string {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const text = messages[index].content.replace(/\s+/g, ' ').trim()
    if (text.length > 0) return text
  }
  return ''
}

function searchableContent(thread: HistoryThread): string {
  const parts: string[] = []
  for (const message of thread.messages) {
    if (message.content.trim().length > 0) parts.push(message.content)
    if (message.attachments) {
      for (const attachment of message.attachments) {
        parts.push(attachment.name)
      }
    }
  }
  for (const attachment of thread.attachments) {
    parts.push(attachment.name)
  }
  return parts.join('\n')
}

export function drawerThreads(state: HistoryState): DrawerThread[] {
  return [...state.threads]
    .sort((a, b) => b.updatedAt - a.updatedAt)
    .map(thread => {
      const explicitTitle = thread.title.replace(/\s+/g, ' ').trim()
      const title =
        explicitTitle.length > 0 ? explicitTitle : truncate(firstUserMessage(thread.messages), 60) || 'New chat'
      const preview = truncate(lastMessagePreview(thread.messages), 90)
      return {
        id: thread.id,
        title,
        preview,
        searchable: searchableContent(thread),
        pinned: thread.pinned
      }
    })
}
