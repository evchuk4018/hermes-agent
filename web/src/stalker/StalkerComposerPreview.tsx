import { StalkerLiveWorkspace } from './StalkerLiveWorkspace'
import { RecallSettings, type SelectedQuote } from './RecallSettings'
import type { Thread } from './live-sessions'
import { ProviderSettings } from './provider-settings'
import { Settings } from './Settings'
import { createPulse, Pulse, readPreferences, savePreferences, theme } from './preferences'
import { loadAgent } from './agent-storage'
import { ActivityLayer } from './StalkerActivity'
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import { StalkerChatDrawer } from './StalkerChatDrawer'
import { StalkerBottomNav } from './StalkerBottomNav'
import { StalkerFixturePanel, createSeedMessages, type StalkerFixturePanelProps } from './StalkerFixturePanel'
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
      ),
      sample('fixture-trip', 'Weekend train trip', 'How should I plan a day trip by train?', 'Choose a walkable destination, check return times, and leave a little flexibility for lunch and exploring.'),
      sample('fixture-camera', 'Film photography basics', 'What should I know before using a film camera?', 'Start with a consistent ISO film, check exposure before each shot, and keep a small note of settings to learn from your results.'),
      sample('fixture-soup', 'Mushroom soup recipe', 'How can I make a simple mushroom soup?', 'Brown sliced mushrooms in batches, soften an onion, add broth and thyme, then simmer before blending to your preferred texture.'),
      sample('fixture-bike', 'Bike chain maintenance', 'What is a simple routine for a bicycle chain?', 'Wipe away dirt, apply chain lubricant sparingly, then wipe off the excess so it does not collect grit.'),
      sample('fixture-river', 'Bridge sketch practice', 'How do I start sketching a simple truss bridge?', 'Draw the supports and span first, then use a repeated triangular grid to lay out the chords and diagonals.'),
      sample('fixture-books', 'Reading list ideas', 'What should I include in a reading list?', 'Pick a few books from different genres, add a short reason for each one, and keep room for recommendations as you discover them.'),
      sample('fixture-coffee', 'Pour-over coffee timing', 'How long should a pour-over brew take?', 'Start with a two-and-a-half to three-minute brew and adjust grind size if the water drains too quickly or slowly.')
    ]
  }
}
// Mount the selected chat immediately, then retain it across switches. An
// unopened history entry needs search metadata, not a second DOM and timers.
function HistoryPanel(props: StalkerFixturePanelProps) {
  const [visited, setVisited] = useState(!!props.selectedChat)
  useEffect(() => {
    if (props.selectedChat) setVisited(true)
  }, [props.selectedChat])
  return props.selectedChat || visited ? <StalkerFixturePanel {...props} /> : null
}

function LiveLayer({children}: {children: ReactNode; active: boolean}) { return <>{children}</> }
export function StalkerComposerPreview({ children, live = false }: { children?: ReactNode; live?: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [memoryThread,setMemoryThread]=useState<Thread>()
  const [quote,setQuote]=useState<SelectedQuote>()
  const [settingsOpenSeq,setSettingsOpenSeq]=useState(0)
  const [preferences, setPreferences] = useState(readPreferences)
  const [saved, setSaved] = useState(true)
  const [pulse] = useState(createPulse)
  const feedback = preferences.haptics ? pulse : undefined
  const [activeTab, setActiveTab] = useState<StalkerTab>(readTabFromLocation)
  const [focusedTab, setFocusedTab] = useState<StalkerTab | null>(null)
  const Layer = live ? LiveLayer : ActivityLayer
  const [agent] = useState(() => live ? undefined : loadAgent())
  const [history, setHistory] = useState<HistoryState>(() => live ? {threads: [], selected: ''} : initialHistory())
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
    if (live) return
    const timer = window.setTimeout(() => saveHistory(history), 100)
    return () => window.clearTimeout(timer)
  }, [history, live])
  useEffect(() => {
    if (live) return
    const persist = () => saveHistory(latest.current)
    window.addEventListener('pagehide', persist)
    return () => {
      window.removeEventListener('pagehide', persist)
    }
  }, [live])
  function handleSelectTab(tab: StalkerTab) {
    if (tab === activeTab) return
    feedback?.()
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
    <Pulse.Provider value={feedback}>
    <div
      ref={shellRef}
      style={theme(preferences.accent)}
      className="stalker-preview"
      data-suppress-nav={navSuppressed ? 'true' : 'false'}
      data-active-tab={activeTab}
    >
      <Settings dialog={dialog} value={preferences} saved={saved} onChange={next => {
        setPreferences(next)
        setSaved(savePreferences(next))
      }}>{live && <ProviderSettings />}{live&&memoryThread&&<RecallSettings key={settingsOpenSeq} thread={memoryThread}
        onQuote={q=>{setQuote(q);dialog.current?.close()}}/>}{children}</Settings>
      <Layer active={activeTab === 'agent'}>
      {live ? <StalkerLiveWorkspace activeTab={activeTab} onTab={handleSelectTab} suppressed={navSuppressed}
        onFocus={handleFocusChange} quote={quote} clearQuote={()=>setQuote(undefined)}
        onSettings={t=>{setMemoryThread(t);setSettingsOpenSeq(n=>n+1);dialog.current?.showModal()}} /> : <StalkerChatDrawer
        onSettings={() => dialog.current?.showModal()}
        enabled
        activeTab={activeTab}
        onSelectTab={handleSelectTab}
        threads={drawerThreads(history)}
        selected={history.selected}
        onSelect={id => {select(id); handleSelectTab('chat')}}
        onNew={() => {createNew(); handleSelectTab('chat')}}
        onRename={rename}
        onPin={pin}
        onDelete={remove}
      >
        <div className="stalker-preview-panels">
          <StalkerFixturePanel
            key="agent"
            thread={agent}
            tab="agent"
            active={activeTab === 'agent'}
            onFocusChange={handleFocusChange}
          />
          {history.threads.map(thread => (
            <HistoryPanel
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
      </StalkerChatDrawer>}
      </Layer>
    </div>
    </Pulse.Provider>
  )
}
