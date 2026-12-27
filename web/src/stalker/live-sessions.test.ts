import {describe,it,expect} from 'vitest'
import {accept,project,type Snapshot} from './live-sessions'
const r:Snapshot={id:'one',requestId:'q',sessionId:'a',afterMessageId:'17',revision:2,status:'running',text:'ab',prompt:'same'}
describe('scoped live history',()=>{
  it('ignores old, duplicate and other-session snapshots instead of appending deltas',()=>{
    for(const bad of [{...r,revision:1,text:'a'},{...r,text:'abab'},{...r,id:'other',revision:7},{...r,sessionId:'b',revision:9}]){
      expect(accept(r,bad,'a')).toBe(r)
    }
    expect(accept(r,{...r,revision:3,text:'abc'},'a')?.text).toBe('abc')
  })
  it('keeps identical earlier turns and replaces the speculative tail with saved history',()=>{
    const prompt={id:'17',role:'user' as const,status:'completed' as const,content:'same'}
    const durable=[prompt,{...prompt,id:'18'}, {id:'19',role:'assistant' as const,status:'completed' as const,content:'verified'}]
    const active=project(durable,r)
    expect(active.map(m=>m.content)).toEqual(['same','same','ab'])
    expect(project(durable,{...r,status:'completed'})).toBe(durable)
    expect(project(durable,{...r,status:'cancelled'}).at(-1)?.status).toBe('stopped')
  })
})
