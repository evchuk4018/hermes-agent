// @vitest-environment jsdom

import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, it, vi } from 'vitest'
import { AttachmentCard } from './StalkerMessageFeed'
import { StalkerLiveFiles } from './StalkerLiveFiles'
import type { LiveTextFile } from './live-files'

it('reuses the attachment card for real downloads, with explicit analysis and delete controls', async () => {
  const container = document.createElement('div')
  document.body.append(container)
  const root = createRoot(container)
  const fake = {id:'local-fixture-id', name:'Fixture.txt'}
  const file: LiveTextFile = {id:'b'.repeat(32), sessionId:'stalker_'+'a'.repeat(32), name:'Data.txt',
    kind:'text/plain',fileKind:'upload',sizeBytes:25,expiresAt:200}
  const onSummarize=vi.fn(), onRemove=vi.fn()
  try {
    await act(async () => root.render(<>
      <ul><AttachmentCard file={fake}/></ul>
      <StalkerLiveFiles files={[file]} onSummarize={onSummarize} onRemove={onRemove}/>
    </>))
    const cards = [...container.querySelectorAll('.stalker-message-attachment')]
    expect(cards).toHaveLength(2)
    expect(cards[0].querySelector('a')).toBeNull()
    const link=cards[1].querySelector('a')
    expect(link?.getAttribute('href')).toBe('/api/stalker/sessions/'+file.sessionId+'/files/'+file.id)
    expect(link?.getAttribute('download')).toBe(file.name)
    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[aria-label="Summarize Data.txt"]')!.click()
      container.querySelector<HTMLButtonElement>('button[aria-label="Delete Data.txt"]')!.click()
    })
    expect(onSummarize).toHaveBeenCalledWith(file)
    expect(onRemove).toHaveBeenCalledWith(file)
  } finally {
    await act(async () => root.unmount())
    container.remove()
  }
})
