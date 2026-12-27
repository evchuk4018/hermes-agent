import { useRef, useState } from 'react'
import { QuestionCard } from './QuestionCard'

interface PendingApproval {
  request_id: string
  tool: string
  description: string
  destination: string
  choices: ['once', 'deny']
}

// The parent supplies only authenticated pending snapshots from the edge.
// This reuses the existing reviewed QuestionCard and never sends tool args.
export function LiveApprovalCard({ runId, approval }: { runId: string; approval: PendingApproval }) {
  return <ApprovalDecision key={runId + '/' + approval.request_id} runId={runId} approval={approval} />
}

function ApprovalDecision({ runId, approval }: { runId: string; approval: PendingApproval }) {
  const [selected, setSelected] = useState<number>()
  const [status, setStatus] = useState('')
  const busy = useRef(false)

  function choose(index: number) {
    const choice = approval.choices[index]
    if (busy.current || selected !== undefined || !['once', 'deny'].includes(choice)) return false
    busy.current = true
    setStatus('Waiting for confirmation')
    const route = '/api/stalker/runs/' + encodeURIComponent(runId) + '/approvals/' +
      encodeURIComponent(approval.request_id)
    void fetch(route, {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ choice }),
    }).then(async response => {
      if (!response.ok || (await response.json()).accepted !== true) {
        throw new Error('Decision unconfirmed')
      }
      setSelected(index)
      setStatus(choice === 'once' ? 'Approval recorded' : 'Rejection recorded')
    }).catch(() => {
      setStatus('Decision unconfirmed. Refresh before trying again.')
    }).finally(() => { busy.current = false })
    // The existing card must not locally lock based only on a tap.
    return false
  }

  return <QuestionCard prompt={approval.description + '\nDestination: ' + approval.destination}
    options={['Approve once', 'Reject']} selected={selected} status={status} onChoose={choose} />
}
