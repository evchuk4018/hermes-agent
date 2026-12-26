export const labels = {
  queued: 'Queued',
  running: 'Working',
  approval: 'Needs approval',
  input: 'Needs input',
  completed: 'Completed',
  failed: 'Failed',
  paused: 'Paused',
  canceled: 'Canceled'
}
export type Status = keyof typeof labels
export const transitions = {
  queued: { Pause: 'paused', Cancel: 'canceled' },
  running: { Pause: 'paused', Cancel: 'canceled' },
  paused: { Resume: 'running', Cancel: 'canceled' },
  input: { Cancel: 'canceled' },
  approval: { Approve: 'completed', Reject: 'canceled' },
  failed: { Retry: 'queued' },
  completed: {},
  canceled: {}
} as const satisfies Record<Status, Record<string, Status>>

const outcomes = {
  Approve: 'Approved the agenda change in this demo only. No invitations sent.',
  Reject: 'Rejected the change. The original agenda stays in place.',
  Pause: 'Paused the demo. Resume to continue.',
  Resume: 'Resumed the demo task.',
  Cancel: 'Canceled the demo task. No further steps.',
  Retry: 'Queued another demo attempt.'
}
export type Action = keyof typeof outcomes
export interface EventEntry {
  text: string
  date: number
  status: Status
}
export interface Task {
  id: string
  title: string
  evidence: string
  events: EventEntry[]
}
export function current(task: Task) {
  return task.events[task.events.length - 1]
}
export function advance(task: Task, action: Action | 'Reply', date: number, reply = ''): Task {
  const { status } = current(task)
  const options: Partial<Record<Action, Status>> = transitions[status]
  const next = action === 'Reply' ? (status === 'input' ? 'running' : status) : options[action]
  if (!next || (action === 'Reply' && !reply.trim())) return task
  const text = action === 'Reply' ? 'You replied · ' + reply.trim() : outcomes[action]
  return { ...task, events: [...task.events, { text, status: next, date }] }
}
export const proposal = 'Move the workshop break from 10:30 to 10:45 in the demo agenda? No invitations will be sent.'
const samples: [string, string, Status, string, string][] = [
  [
    'agenda',
    'Update the workshop agenda',
    'approval',
    proposal,
    'Original agenda · Practice 9:45–10:30, break 10:30–10:40.'
  ],
  [
    'studio',
    'Check studio availability',
    'completed',
    'The east studio has space for eight on Saturday morning.',
    'Room list · East 10 seats, West 6 seats.'
  ],
  [
    'supplies',
    'Compare supply lists',
    'running',
    'Matching the materials for each table against the stock list.',
    'Stock list · 12 pencils, 10 pads, 4 rulers.'
  ],
  [
    'prints',
    'Prepare a print layout',
    'failed',
    'The sample poster is missing a font. Retry with a system font.',
    'Layout report · Missing heading font on page 2.'
  ],
  [
    'route',
    'Map the riverside walk',
    'queued',
    'Waiting to compare the two paths from the station to the studio.',
    'Map notes · Towpath 1.2 km, park path 1.6 km.'
  ],
  [
    'coffee',
    'Collect coffee recipes',
    'paused',
    'Saved two recipes for the morning session. Ready to resume.',
    'Recipe index · Cold brew and pour-over.'
  ],
  [
    'photo',
    'Organize the spring photo collection',
    'completed',
    'Sorted the sample photos into portrait and landscape sets.',
    'Photo index · 6 portraits, 12 landscapes.'
  ],
  [
    'reading',
    'Build a short reading list for beginners',
    'running',
    'Checking the length and level of each chapter.',
    'Book notes · Chapters 1 and 3 cover the basics.'
  ],
  [
    'cover',
    'Choose a cover for the field notebook',
    'input',
    'Which sketch should go on the front cover? Both versions are ready for review.',
    'Cover proofs · A shows a river bend. B shows a pine grove.'
  ],
  [
    'schedule',
    'Check the practice schedule',
    'canceled',
    'Stopped after the afternoon session moved to next week.',
    'Calendar sample · Tuesday session postponed.'
  ],
  [
    'kit',
    'Pack a travel painting kit',
    'completed',
    'A pocket palette and two brushes fit the small canvas pouch.',
    'Kit list · Round brush, flat brush, pocket palette.'
  ]
]
export function createTasks(now = Date.now()): Task[] {
  return samples.map(([id, title, status, text, evidence], i) => {
    const date = now - (i + 1) * 60000
    return {
      id,
      title,
      evidence,
      events: [
        { text: 'Task started', date: date - 60000, status: 'queued' },
        { text, date, status }
      ]
    }
  })
}
