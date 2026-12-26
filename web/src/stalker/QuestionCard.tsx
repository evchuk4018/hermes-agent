import { Check } from 'lucide-react'
import { useId, useLayoutEffect, useRef } from 'react'
import type { Question } from './types'

interface Props extends Question {
  onChoose: (index: number) => boolean
  className?: string
  status?: string
}

export function QuestionCard({ prompt, options, selected, onChoose, className = '', status }: Props) {
  const id = useId()
  const group = useRef<HTMLDivElement>(null)
  const submitted = useRef(false)
  const restoreFocus = useRef(false)
  const locked = selected !== undefined
  useLayoutEffect(() => {
    if (locked && restoreFocus.current) {
      group.current?.focus({ preventScroll: true })
      restoreFocus.current = false
    }
  }, [locked])
  return (
    <div className={`question-card ${className}`} role="group" aria-labelledby={id} ref={group} tabIndex={-1}>
      <p id={id}>{prompt}</p>
      <div className="question-options">
        {options.map((text, index) => (
          <button
            type="button"
            key={text}
            aria-describedby={id}
            aria-pressed={locked ? selected === index : undefined}
            disabled={locked}
            onClick={event => {
              if (locked || submitted.current) return
              const focused = event.currentTarget === document.activeElement
              if (!onChoose(index)) return
              submitted.current = true
              restoreFocus.current = focused
            }}
          >
            {text}
            <Check size={17} aria-hidden />
          </button>
        ))}
      </div>
      <span className="question-status" role="status">
        {status ?? (locked ? `Selected ${options[selected]}` : '')}
      </span>
    </div>
  )
}
