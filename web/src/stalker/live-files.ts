import type { StalkerAttachment } from './types'

const sessionRe = /^stalker_[a-f0-9]{32}$/
const fileRe = /^[a-f0-9]{32}$/
const nameRe = /^[A-Za-z0-9][A-Za-z0-9 _-]{0,74}\.txt$/i
export const MAX_STALKER_FILE = 256 * 1024

export interface LiveTextFile extends StalkerAttachment {
  sessionId: string
  sizeBytes: number
  kind: 'text/plain' | 'application/pdf'
  fileKind: 'upload' | 'artifact'
  expiresAt: number
}

function base(sessionId: string): string {
  if (!sessionRe.test(sessionId)) throw Error('No verified file session.')
  return '/api/stalker/sessions/' + sessionId + '/files'
}

export function fileDownloadHref(file: StalkerAttachment): string | undefined {
  if (!file.sessionId || !sessionRe.test(file.sessionId) || !fileRe.test(file.id)) return undefined
  return base(file.sessionId) + '/' + file.id
}

function validateFile(sessionId: string, value: unknown): LiveTextFile {
  const row = value as Record<string, unknown> | null
  if (!row || typeof row.id !== 'string' || !fileRe.test(row.id) ||
      typeof row.name !== 'string' || !((row.type === 'text/plain' && nameRe.test(row.name)) ||
        (row.type === 'application/pdf' && row.name === 'Text summary.pdf' && row.kind === 'artifact')) ||
      typeof row.size !== 'number' || !Number.isInteger(row.size) ||
      row.size < 1 || row.size > MAX_STALKER_FILE ||
      (row.type !== 'text/plain' && row.type !== 'application/pdf') || (row.kind !== 'upload' && row.kind !== 'artifact') ||
      typeof row.expires !== 'number' || !Number.isSafeInteger(row.expires)) {
    throw Error('Stalker returned an invalid file reference.')
  }
  return {id: row.id, sessionId, name: row.name, sizeBytes: row.size, kind: row.type,
    fileKind: row.kind, expiresAt: row.expires}
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response
  try {
    response = await fetch(path, {...init, credentials: 'same-origin', cache: 'no-store',
      redirect: 'error', signal: AbortSignal.timeout(30000)})
  } catch {
    throw Error('File service disconnected. Check your connection.')
  }
  if (!response.ok) {
    if (response.status === 404) throw Error('File or session unavailable.')
    if (response.status === 413) throw Error('File is too large.')
    if (response.status === 401 || response.status === 403) throw Error('Sign in to the correct Stalker session.')
    throw Error('File service could not complete the request.')
  }
  return response
}

export async function listTextFiles(sessionId: string): Promise<LiveTextFile[]> {
  const value: unknown = await (await request(base(sessionId))).json()
  const files = (value as {files?:unknown} | null)?.files
  if (!Array.isArray(files) || files.length > 32) throw Error('Invalid file list.')
  return files.map(item => validateFile(sessionId, item))
}

export async function uploadTextFile(sessionId: string, file: File): Promise<LiveTextFile> {
  if (!nameRe.test(file.name) || file.size === 0 || file.size > MAX_STALKER_FILE ||
      (file.type && file.type !== 'text/plain')) throw Error('Choose a plain text (.txt) file under 256 KiB.')
  const response = await request(base(sessionId), {method:'POST', body:file,
    headers:{'Content-Type':'text/plain', 'X-Stalker-Filename':file.name}})
  return validateFile(sessionId, await response.json())
}

export async function removeTextFile(file: LiveTextFile): Promise<void> {
  const path = fileDownloadHref(file)
  if (!path) throw Error('Invalid file reference.')
  await request(path, {method:'DELETE'})
}

export async function summarizeTextFile(file: LiveTextFile): Promise<LiveTextFile> {
  const path = fileDownloadHref(file)
  if (!path) throw Error('Invalid file reference.')
  const response = await request(path + '/summary?format=pdf', {method:'POST'})
  return validateFile(file.sessionId, await response.json())
}
