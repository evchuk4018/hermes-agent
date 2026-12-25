import { useCallback, useEffect, useRef, useState } from 'react'
import { StalkerChatDrawer } from './StalkerChatDrawer'
import { StalkerBottomNav } from './StalkerBottomNav'
import { StalkerFixturePanel, createSeedMessages } from './StalkerFixturePanel'
import { useStalkerKeyboardInset } from './use-keyboard-inset'
import {
  createThread,
  drawerThreads,
  loadHistory,
  saveHistory,
  type HistoryThread,
  type HistoryState
} from './chat-history'
import type { StalkerTab, StalkerMessage } from './types'
import './stalker-preview.css'
function readTabFromLocation(): StalkerTab {
  return typeof window !== 'undefined' && window.location.hash.toLowerCase() === '#chat' ? 'chat' : 'agent'
}
function sample(id: string, title: string, question: string, answer: string): HistoryThread {
  const messages: StalkerMessage[] = [
    { id: id + '-msg-1', content: question, role: 'user', status: 'completed' },
    { id: id + '-msg-2', content: answer, role: 'assistant', status: 'completed' }
  ]
  return createThread(id, messages, title)
}
function initialHistory(): HistoryState {
  const loaded = loadHistory()
  if (loaded) return loaded
  const main = createThread('fixture-chat', createSeedMessages('chat'), 'Why the sky is blue')
  main.pinned = true
  return {
    selected: main.id,
    threads: [
      main,
      sample(
        'fixture-garden',
        'A small balcony garden',
        'What herbs grow well in a sunny balcony?',
        'Basil, rosemary and thyme thrive with bright sunlight. Start with three pots and water when the soil dries.'
      ),
      sample(
        'fixture-physics',
        'Pendulum experiment',
        "How does a pendulum's length affect its period?",
        'For small angles, the period is proportional to the square root of the length. Doubling length multiplies the period by the square root of two.'
      )
    ]
  }
}
export function StalkerComposerPreview() {
  const [activeTab, setActiveTab] = useState<StalkerTab>(readTabFromLocation)
  const [focusedTab, setFocusedTab] = useState<StalkerTab | null>(null)
  const [history, setHistory] = useState<HistoryState>(initialHistory)
  const shellRef = useRef<HTMLDivElement>(null)
  const latest = useRef(history)
  latest.current = history
  const keyboardInset = useStalkerKeyboardInset()
  const navSuppressed = focusedTab !== null || keyboardInset > 0
  useEffect(() => {
    const sync = () => setActiveTab(readTabFromLocation())
    window.addEventListener('popstate', sync)
    window.addEventListener('hashchange', sync)
    return () => {
      window.removeEventListener('popstate', sync)
      window.removeEventListener('hashchange', sync)
    }
  }, [])
  useEffect(() => {
    setFocusedTab(null)
    const el = document.activeElement
    if (el instanceof HTMLElement && shellRef.current?.contains(el)) {
      const panel = el.closest<HTMLElement>('[data-stalker-panel]')
      if (panel && (panel.dataset.tab !== activeTab || panel.dataset.active === 'false')) el.blur()
    }
  }, [activeTab, history.selected])
  useEffect(() => {
    const timer = window.setTimeout(() => saveHistory(history), 100)
    return () => window.clearTimeout(timer)
  }, [history])
  useEffect(() => {
    const persist = () => saveHistory(latest.current)
    window.addEventListener('pagehide', persist)
    return () => {
      window.removeEventListener('pagehide', persist)
    }
  }, [])
  function handleSelectTab(tab: StalkerTab) {
    if (tab === activeTab) return
    setActiveTab(tab)
    const hash = '#' + tab
    if (window.location.hash !== hash) window.history.pushState({ stalkerTab: tab }, '', hash)
  }
  const handleFocusChange = useCallback(
    (tab: StalkerTab, focused: boolean) => setFocusedTab(current => (focused ? tab : current === tab ? null : current)),
    []
  )
  const updateSnapshot = useCallback(
    (id: string, snapshot: Pick<HistoryThread, 'messages' | 'draft' | 'attachments' | 'modelId' | 'scrollTop'>) => {
      setHistory(prev => {
        const thread = prev.threads.find(t => t.id === id)
        if (!thread) return prev
        if (
          thread.messages === snapshot.messages &&
          thread.draft === snapshot.draft &&
          thread.attachments === snapshot.attachments &&
          thread.modelId === snapshot.modelId &&
          thread.scrollTop === snapshot.scrollTop
        )
          return prev
        const changedMessages = thread.messages !== snapshot.messages
        return {
          ...prev,
          threads: prev.threads.map(t =>
            t.id === id ? { ...t, ...snapshot, updatedAt: changedMessages ? Date.now() : t.updatedAt } : t
          )
        }
      })
    },
    []
  )
  function createNew() {
    const id = 'chat-' + (globalThis.crypto?.randomUUID?.() ?? Date.now() + '-' + Math.random())
    const thread = createThread(id)
    setHistory(prev => ({ threads: [thread, ...prev.threads], selected: id }))
  }
  function select(id: string) {
    setHistory(prev => (prev.threads.some(t => t.id === id) ? { ...prev, selected: id } : prev))
  }
  function rename(id: string, title: string) {
    setHistory(prev => ({ ...prev, threads: prev.threads.map(t => (t.id === id ? { ...t, title } : t)) }))
  }
  function pin(id: string) {
    setHistory(prev => ({ ...prev, threads: prev.threads.map(t => (t.id === id ? { ...t, pinned: !t.pinned } : t)) }))
  }
  function remove(id: string) {
    setHistory(prev => {
      let threads = prev.threads.filter(t => t.id !== id)
      if (!threads.length) threads = [createThread('chat-' + (globalThis.crypto?.randomUUID?.() ?? Date.now()))]
      const selected =
        prev.selected === id ? [...threads].sort((a, b) => b.updatedAt - a.updatedAt)[0].id : prev.selected
      return { threads, selected }
    })
  }
  return (
    <div
      ref={shellRef}
      className="stalker-preview"
      data-suppress-nav={navSuppressed ? 'true' : 'false'}
      data-active-tab={activeTab}
    >
      <StalkerChatDrawer
        enabled={activeTab === 'chat'}
        threads={drawerThreads(history)}
        selected={history.selected}
        onSelect={select}
        onNew={createNew}
        onRename={rename}
        onPin={pin}
        onDelete={remove}
      >
        <div className="stalker-preview-panels">
          <StalkerFixturePanel
            key="agent"
            tab="agent"
            active={activeTab === 'agent'}
            onFocusChange={handleFocusChange}
          />
          {history.threads.map(thread => (
            <StalkerFixturePanel
              key={thread.id}
              tab="chat"
              thread={thread}
              selectedChat={thread.id === history.selected}
              active={activeTab === 'chat' && thread.id === history.selected}
              onFocusChange={handleFocusChange}
              onSnapshot={updateSnapshot}
            />
          ))}
        </div>
        <StalkerBottomNav activeTab={activeTab} onSelect={handleSelectTab} suppressed={navSuppressed} />
      </StalkerChatDrawer>
    </div>
  )
}
