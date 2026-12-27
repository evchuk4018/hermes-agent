import { afterEach, expect, it, vi } from 'vitest'
import { fileDownloadHref, listTextFiles, summarizeTextFile, uploadTextFile } from './live-files'

const sid = 'stalker_' + 'a'.repeat(32)
const fid = 'b'.repeat(32)
const valid = {id: fid, name:'Text.txt', kind:'upload', size:7, type:'text/plain', expires:200}
const root = '/api/stalker/sessions/' + sid + '/files'

afterEach(() => vi.unstubAllGlobals())
it('only accepts session file references, not externally supplied paths', () => {
  expect(fileDownloadHref({id: fid, sessionId:sid, name: 'Text.txt'})).toBe(root + '/' + fid)
  expect(fileDownloadHref({id:'../../outside',sessionId:sid,name:'Text.txt'})).toBeUndefined()
  expect(fileDownloadHref({id:fid,sessionId:'//other.host',name:'Text.txt'})).toBeUndefined()
  expect(fileDownloadHref({id:fid,name:'Fixture.txt'})).toBeUndefined()
})
it('rehydrates real file metadata and posts summaries to exact session', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({files:[valid]}), {status:200}))
    .mockResolvedValueOnce(new Response(JSON.stringify({...valid, name:'Text summary.pdf', type:'application/pdf', kind:'artifact'}), {status:201}))
  vi.stubGlobal('fetch', fetcher)
  const [file] = await listTextFiles(sid)
  expect(file).toMatchObject({id:fid, sessionId:sid, kind:'text/plain', fileKind:'upload'})
  expect(await summarizeTextFile(file)).toMatchObject({fileKind:'artifact',kind:'application/pdf',name:'Text summary.pdf'})
  expect(fetcher.mock.calls[0][0]).toBe(root)
  expect(fetcher.mock.calls[1][0]).toBe(root + '/' + fid + '/summary?format=pdf')
  expect(fetcher.mock.calls[1][1]).toMatchObject({method:'POST',credentials:'same-origin',redirect:'error'})
})
it('refuses invalid uploads and server-returned references', async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({files:[{...valid,id:'https://bad/'}]})))
  vi.stubGlobal('fetch', fetcher)
  await expect(uploadTextFile(sid,{name:'script.html',type:'text/html',size:5} as File)).rejects.toThrow('plain text')
  expect(fetcher).not.toHaveBeenCalled()
  await expect(listTextFiles(sid)).rejects.toThrow('invalid file reference')
})
