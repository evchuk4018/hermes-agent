import { useEffect, useId, useRef } from 'react'

// Read the latest revealed word from the browser's post-layout intersection
// record. No scroll listener, bounding-box read or React update per frame.
function useGaze(active: boolean) {
  const button = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const el = button.current
    const shell = el?.closest('.stalker-preview')
    const feed = shell?.querySelector('[data-tab="agent"] .stalker-message-feed')
    const drawer = shell?.querySelector('.stalker-drawer-root')
    if (!el || !feed || !drawer || !active) return
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    let enabled = false
    let blink: number
    let glance: number
    let rest: number
    let tracking = false

    function look(x: number, y: number) {
      el!.style.setProperty('--gaze-x', x.toFixed(2) + 'px')
      el!.style.setProperty('--gaze-y', y.toFixed(2) + 'px')
    }
    function idle() {
      if (!tracking) {
        look(Math.random() * 5 - 2.5, Math.random() * 2 - .4)
        rest = window.setTimeout(() => look(0, 0), 550 + Math.random() * 720)
      }
      glance = window.setTimeout(idle, 2600 + Math.random() * 3100)
    }
    function blinkOnce() {
      el!.querySelectorAll('.frog-eye').forEach((eye, index) => {
        eye.animate?.([{ transform: 'scaleY(1)' }, { transform: 'scaleY(.07)', offset: .43 },
          { transform: 'scaleY(1)' }], { duration: 165, delay: index * 13, easing: 'ease-in-out' })
      })
      blink = window.setTimeout(blinkOnce, 2850 + Math.random() * 3550)
    }
    const observer = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver(entries => {
      if (!enabled) return
      observer?.disconnect()
      const entry = entries.at(-1)
      if (!entry?.isIntersecting) return
      const { x, width } = entry.boundingClientRect
      const viewport = entry.rootBounds?.width || window.innerWidth
      const direction = Math.min(1, Math.max(-1, (x + width / 2) / viewport * 2 - 1))
      tracking = true
      window.clearTimeout(rest)
      look(direction * 5.5, 3.35 - Math.abs(direction))
      rest = window.setTimeout(() => {
        tracking = false
        look(0, 0)
      }, 380)
    })
    function reveal(event: Event) {
      if (!(event.target instanceof HTMLElement) || !event.target.matches('.stalker-flow-word')) return
      if (!event.target.closest('[data-message-status="generating"]')) return
      observer?.disconnect()
      observer?.observe(event.target)
    }
    function stop() {
      enabled = false
      tracking = false
      window.clearTimeout(blink)
      window.clearTimeout(glance)
      window.clearTimeout(rest)
      observer?.disconnect()
      feed!.removeEventListener('animationstart', reveal)
      el!.querySelectorAll('.frog-eye').forEach(eye => {
        eye.getAnimations?.().forEach(animation => animation.cancel())
      })
      el!.removeAttribute('data-awake')
      look(0, 0)
    }
    function sync() {
      const covered = drawer!.matches('[data-drawer-open=true], [data-dragging], [data-settling]')
      el!.inert = covered
      if (covered || reduced?.matches || document.hidden) {
        stop()
      } else if (!enabled) {
        enabled = true
        el!.setAttribute('data-awake', '')
        feed!.addEventListener('animationstart', reveal)
        glance = window.setTimeout(idle, 650 + Math.random() * 550)
        blink = window.setTimeout(blinkOnce, 1500 + Math.random() * 850)
      }
    }
    const visibility = new MutationObserver(sync)
    visibility.observe(drawer, { attributeFilter: ['data-drawer-open', 'data-dragging', 'data-settling'] })
    reduced?.addEventListener?.('change', sync)
    document.addEventListener('visibilitychange', sync)
    sync()
    return () => {
      stop()
      visibility.disconnect()
      document.removeEventListener('visibilitychange', sync)
      reduced?.removeEventListener?.('change', sync)
    }
  }, [active])
  return button
}

export function Mascot({ open, active, decorative = false }: { open?: () => void; active: boolean; decorative?: boolean }) {
  const ref = useGaze(active)
  const id = useId()
  return (
    <button type="button" ref={ref} className="activity-frog" aria-label={decorative ? undefined : "Open Activity"}
      aria-haspopup={decorative ? undefined : "dialog"} onClick={open} disabled={!active || decorative} aria-hidden={!active || decorative}>
      <svg viewBox="0 0 140 120" aria-hidden>
        <defs>
          <radialGradient id={id + 'lime'} cx="42%" cy="32%" r="72%">
            <stop stopColor="#b8da0e" />
            <stop offset=".62" stopColor="#ABCF11" />
            <stop offset=".9" stopColor="#a3bf09" />
            <stop offset="1" stopColor="#98b508" />
          </radialGradient>
          <radialGradient id={id + 'light'}>
            <stop stopColor="#fffedb" stopOpacity=".74" />
            <stop offset="1" stopColor="#fffedb" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={id + 'silk'} x2="0" y2="1">
            <stop stopColor="#29282b" />
            <stop offset="1" stopColor="#161518" />
          </linearGradient>
          <clipPath id={id + 'left'}><circle cx="40" cy="26.5" r="10.8" /></clipPath>
          <clipPath id={id + 'right'}><circle cx="99" cy="26.5" r="14" /></clipPath>
        </defs>
        <g className="frog-body">
          <path
            fill={`url(#${id}lime)`}
            d="M19 34C15 8 39 -3 55 12C60 17 63 22 70 22S80 16 85 11C101 -3 124 10 120 32C118 43 133 44 133 66C133 92 112 108 90 108H48C22 108 6 88 6 67C6 47 20 45 19 34Z"
          />
          <g fill={`url(#${id}light)`}>
            <ellipse cx="30" cy="15" rx="13" ry="9" transform="rotate(-34 30 15)" />
            <ellipse cx="81" cy="25" rx="13" ry="10" />
            <ellipse cx="44" cy="47" rx="34" ry="10" transform="rotate(-11 44 47)" opacity=".65" />
            <ellipse cx="30" cy="48" rx="13" ry="6" transform="rotate(23 30 48)" opacity=".55" />
          </g>
          <g className="frog-eye">
            <circle cx="40" cy="26.5" r="10.8" fill="#ffffed" />
            <g clipPath={`url(#${id}left)`}>
              <circle className="frog-pupil" cx="41" cy="26.5" r="9" fill="#161618" />
            </g>
          </g>
          <g className="frog-eye">
            <circle cx="99" cy="26.5" r="14" fill="#ffffe8" />
            <g clipPath={`url(#${id}right)`}>
              <circle className="frog-pupil" cx="97" cy="26.5" r="9" fill="#181818" />
            </g>
          </g>
          <g fill="none" stroke="#202013" strokeWidth="3.8">
            <circle cx="99" cy="26.5" r="14" />
            <path d="M112 32C115 47 120 53 134 56" strokeLinecap="round" />
          </g>
          <path
            fill={`url(#${id}silk)`}
            d="M69 101Q70 99 74 97L94 89Q101 87 101 94V111Q101 117 95 115L74 107Q70 106 69 103Q68 106 64 107L44 115Q37 117 37 111V94Q37 87 44 89L64 97Q68 98 69 101Z"
          />
          <circle cx="69" cy="102" r="2.5" fill="#19191b" />
        </g>
      </svg>
    </button>
  )
}
