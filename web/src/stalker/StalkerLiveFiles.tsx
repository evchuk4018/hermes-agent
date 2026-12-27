import { useEffect, useRef, useState } from 'react'
import { AttachmentCard } from './StalkerMessageFeed'
import { listTextFiles, removeTextFile, summarizeTextFile, uploadTextFile, type LiveTextFile } from './live-files'

interface FileState {
  sid: string
  files: LiveTextFile[]
  busy: boolean
  error: string
}
function blank(sid: string): FileState {
  return {sid, files: [], busy: false, error: ''}
}

/** Explicit session files, not model attachments. Rehydrate after a reload. */
export function useSessionFiles(sid: string) {
  const [state, setState] = useState<FileState>(() => blank(sid))
  const lifecycle = useRef({sid, seq: 0})
  const handling = useRef(false)
  useEffect(() => {
    const scope = {sid, seq: lifecycle.current.seq + 1}
    lifecycle.current = scope
    handling.current = true
    setState({...blank(sid), busy: true})
    listTextFiles(sid).then(
      files => { if (lifecycle.current === scope) setState({...blank(sid), files}) },
      err => { if (lifecycle.current === scope) setState({...blank(sid), error: err instanceof Error ? err.message : 'Files unavailable.'}) },
    ).finally(() => { if (lifecycle.current === scope) handling.current = false })
    return () => {
      lifecycle.current = {sid: '', seq: scope.seq + 1}
      handling.current = false
    }
  }, [sid])
  async function action(fn: () => Promise<unknown>) {
    if (handling.current || lifecycle.current.sid !== sid) return
    const scope = lifecycle.current
    handling.current = true
    setState(prev => ({...prev, busy: true, error: ''}))
    let error = ''
    try {
      await fn()
    } catch (err) {
      error = err instanceof Error ? err.message : 'File action failed.'
    }
    if (lifecycle.current !== scope) return
    try {
      const files = await listTextFiles(sid)
      if (lifecycle.current === scope) setState({sid, files, busy: false, error})
    } catch {
      if (lifecycle.current === scope) {
        setState({...blank(sid), error: error || 'Files unavailable. Reload to check.'})
      }
    } finally {
      if (lifecycle.current === scope) handling.current = false
    }
  }
  return {
    ...(state.sid === sid ? state : {...blank(sid), busy: true}),
    attach: (files: File[]) => action(async () => {
      for (const file of files.slice(0, 32)) {
        if (lifecycle.current.sid !== sid) break
        await uploadTextFile(sid, file)
      }
      if (files.length > 32) throw Error('At most 32 files per session.')
    }),
    remove: (file: LiveTextFile) => action(async () => {
      if (file.sessionId === sid) await removeTextFile(file)
    }),
    summarize: (file: LiveTextFile) => action(async () => {
      if (file.sessionId === sid) await summarizeTextFile(file)
    }),
  }
}

export function StalkerLiveFiles({files, onSummarize, onRemove, disabled}: {
  files: LiveTextFile[]
  onSummarize: (file: LiveTextFile) => void
  onRemove: (file: LiveTextFile) => void
  disabled?: boolean
}) {
  if (!files.length) return null
  return <section aria-label="Session files">
    {files.map(file => <div key={file.id} role="group" aria-label={file.name}>
      <ul className="stalker-message-attachments"><AttachmentCard file={file} /></ul>
      {file.fileKind === 'upload' && <button type="button" className="stalker-text-button" disabled={disabled}
        aria-label={`Summarize ${file.name}`} onClick={() => onSummarize(file)}>Summarize text</button>}
      <button type="button" className="stalker-text-button" disabled={disabled}
        aria-label={`Delete ${file.name}`} onClick={() => onRemove(file)}>Delete</button>
    </div>)}
  </section>
}
