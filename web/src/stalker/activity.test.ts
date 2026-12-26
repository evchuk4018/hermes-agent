import { describe, expect, it } from 'vitest'
import { advance, createTasks, current, transitions, type Action, type Status } from './activity'

describe('Agent demo lifecycle', () => {
  const tasks = createTasks(1000000)
  const sample = (status: Status) => tasks.find(t => current(t).status === status)!
  it.each<[Status, Action, Status]>([
    ['approval', 'Approve', 'completed'],
    ['approval', 'Reject', 'canceled'],
    ['running', 'Pause', 'paused'],
    ['paused', 'Resume', 'running'],
    ['running', 'Cancel', 'canceled'],
    ['queued', 'Cancel', 'canceled'],
    ['input', 'Cancel', 'canceled'],
    ['failed', 'Retry', 'queued']
  ])('%s → %s is applied only once', (status, action, target) => {
    const before = sample(status)
    const after = advance(before, action, 1234567)
    expect(current(after)).toMatchObject({ status: target, date: 1234567 })
    expect(advance(after, action, 1234568)).toBe(after)
    expect(before.events).toHaveLength(2)
    expect(after.events.slice(0, 2)).toEqual(before.events)
  })
  it('accepts input but never treats a message as approval', () => {
    for (const task of tasks) {
      const { status } = current(task)
      expect(advance(task, 'Reply', 0, ' ')).toBe(task)
      const next = current(advance(task, 'Reply', 1000001, 'yes'))
      expect(next.status).toBe(status === 'input' ? 'running' : status)
      for (const a of ['Approve', 'Reject', 'Retry', 'Pause', 'Cancel', 'Resume'] as const) {
        if (!(a in transitions[status])) expect(advance(task, a, 0)).toBe(task)
      }
    }
  })
})
