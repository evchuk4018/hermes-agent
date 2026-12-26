import { AGENT_KEY, saveLocal } from "./agent-storage";
import { proposal } from "./activity";
import { memo, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { StalkerComposer } from "./StalkerComposer";
import { StalkerMessageFeed } from "./StalkerMessageFeed";
import type { HistoryThread } from "./chat-history";
import type {
  StalkerAttachment,
  StalkerComposerStatus,
  StalkerMessage,
  StalkerModelOption,
  StalkerSendPayload,
  StalkerSource,
  StalkerTab,
  StalkerVoiceState,
} from "./types";

const FIXTURE_MODELS: StalkerModelOption[] = [
  { id: "fixture-flash", provider: "Fixture", label: "Demo Flash" },
  { id: "fixture-think", provider: "Fixture", label: "Demo Think" },
];

const TAB_LABELS: Record<StalkerTab, string> = {
  agent: "Agent",
  chat: "Chat",
};

type SeedMessage = Pick<StalkerMessage, "role" | "content"> &
  Pick<Partial<StalkerMessage>, "attachments" | "taskId" | "question">;

const FORMAT_QUESTION = {
  prompt: "How would you like everyone to share their projects?",
  options: ["Quick demos", "Small groups", "A gallery walk"],
};

const AGENT_SEED: SeedMessage[] = [
  {
    role: "user",
    content:
      "I'm planning a relaxed half-day workshop for eight people on Saturday. Can you help me shape a simple morning plan?",
  },
  {
    role: "assistant",
    content:
      "Of course. A comfortable shape for a half-day is: **arrive and settle** (15 min), **one hands-on block** (60 min), **a short break**, then **a small group share** (30 min). Keep the goal narrow so people leave with one finished thing.",
  },
  {
    role: "user",
    content:
      "I like that. Could you suggest a theme that works for mixed experience levels? I added the rough agenda file for reference.",
    attachments: [
      {
        id: "fixture-attachment-seed-agent",
        name: "weekend-agenda.txt",
        sizeBytes: 2048,
        kind: "text/plain",
      },
    ],
  },
  {
    role: "assistant",
    content:
      "Try a “make one small useful thing” theme — for example, a personal one-page site or a tiny automations checklist. Give each person a starter template so beginners can finish, and leave an optional stretch step for anyone who moves faster.",
    question: FORMAT_QUESTION,
  },
  {
    role: "user",
    content:
      "Would a short break in the middle help people stay fresh?",
  },
  {
    role: "assistant",
    content: proposal,
    taskId: "agenda",
  },
];

const CHAT_SEED: SeedMessage[] = [
  {
    role: "user",
    content:
      "Why does the sky look blue during the day and turn red near sunset?",
  },
  {
    role: "assistant",
    content:
      "Sunlight contains all visible colors. Air scatters shorter wavelengths — blue — much more strongly than red, so blue light reaches your eyes from all across the sky. Near sunset the light travels through more atmosphere, scattering most of the blue away and leaving warmer reds and oranges.",
  },
  {
    role: "user",
    content:
      "So the sunset color is basically the same effect over a longer path?",
  },
  {
    role: "assistant",
    content:
      "Exactly. It is the same scattering process, just stretched over a much longer path through the air. Dust and water droplets can shift the result a little, which is why no two sunsets look quite alike.",
  },
  {
    role: "user",
    content:
      "Does that mean the sun looks redder when it is lower in the sky?",
  },
  {
    role: "assistant",
    content:
      "Right. A lower sun sends light through more air, so the blue end scatters away before reaching you. That leaves the reds and oranges to travel straight to your eyes.",
  },
];

export function createSeedMessages(tab: StalkerTab): StalkerMessage[] {
  const threadId = `fixture-${tab}`;
  const seeds = tab === "agent" ? AGENT_SEED : CHAT_SEED;
  return seeds.map((seed, index) => ({
    id: `${threadId}-msg-${index + 1}`,
    taskId: seed.taskId,
    question: seed.question,
    role: seed.role,
    content: seed.content,
    status: "completed",
    ...(seed.attachments ? { attachments: seed.attachments } : {}),
  }));
}

const DEMO_SEARCH_SOURCES: StalkerSource[] = [
  {
    id: "S1",
    title: "Example Domain (Demo source)",
    url: "https://example.com",
    description:
      "Reserved example domain shown only for this local demo; it was not fetched.",
  },
  {
    id: "S2",
    title: "IANA Example Domains (Demo source)",
    url: "https://www.iana.org/help/example-domains",
    description:
      "Illustrative IANA reference for example domains; not a live search result.",
  },
];

const SEARCH_DEMO_CONTENT = [
  "Here are two **example references** for the source interface.",
  "",
  "- [S1](https://example.com) — Example Domain is a reserved example address.",
  "- [S2](https://www.iana.org/help/example-domains) — IANA explains why these domains are set aside.",
  "",
  "This is a local demo; no live search was performed.",
].join("\n");

const RICH_DEMO_CONTENT = [
  "## Markdown demo",
  "",
  "This local fixture renders **bold**, *italic*, `inline code`, and a [safe example link](https://example.com).",
  "",
  "### Quiet formatting",
  "",
  "- Headings and lists stay compact",
  "- Inline code uses a dark surface",
  "- Tables scroll sideways on narrow screens",
  "",
  "```ts",
  "const greeting = (name: string) => `Hello, ${name}`;",
  'console.log(greeting("Stalker"));',
  "```",
  "",
  "| Example | Value |",
  "| --- | --- |",
  "| Mode | Local demo |",
  "| Network | None |",
  "",
  "Inline math: $a^2 + b^2 = c^2$",
  "",
  "$$",
  "E = mc^2",
  "$$",
].join("\n");

type DemoKind = "search" | "rich" | null;

interface SyntheticReply {
  content: string;
  sources?: StalkerSource[];
  demoKind: DemoKind;
}

function classifyDemoQuery(query: string): DemoKind {
  if (/markdown|code|table|math/i.test(query)) return "rich";
  if (/\bsearch\b|look\s+up|sources?\b/i.test(query)) return "search";
  return null;
}

function buildSyntheticReply(tab: StalkerTab, query: string): SyntheticReply {
  const demoKind = classifyDemoQuery(query);
  if (demoKind === "search") {
    return {
      content: SEARCH_DEMO_CONTENT,
      sources: DEMO_SEARCH_SOURCES,
      demoKind,
    };
  }
  if (demoKind === "rich") {
    return { content: RICH_DEMO_CONTENT, demoKind };
  }
  if (tab === "agent") {
    return {
      content:
        "Local demo: this synthetic conversation stays in this browser — no model or network call was made.",
      demoKind,
    };
  }
  return {
    content:
      "Local demo: this chat reply is synthetic and streamed locally. Nothing left this device.",
    demoKind,
  };
}

function splitIntoChunks(text: string): string[] {
  // Treat complete inline markdown constructs as one queue unit. A citation or
  // bold phrase should not flash raw punctuation before it resolves.
  return text.match(/(?:\*\*[^*\n]+\*\*|\[[^\]\n]+\]\([^\s)]+\)|`[^\n`]+`|\$[^\n$]+\$|\S+)\s*/g) ?? [text];
}

interface ActiveTurn {
  userId: string;
  assistantId: string;
  payload: StalkerSendPayload;
}

export interface StalkerFixturePanelProps {
  tab: StalkerTab;
  active: boolean;
  onFocusChange: (tab: StalkerTab, focused: boolean) => void;
  thread?: HistoryThread & { unread?: boolean };
  selectedChat?: boolean;
  onSnapshot?: (id: string, snapshot: Pick<HistoryThread, "messages" | "draft" | "attachments" | "modelId" | "scrollTop">) => void;
}

export const StalkerFixturePanel = memo(function StalkerFixturePanel({
  tab,
  active,
  onFocusChange,
  thread, selectedChat, onSnapshot,
}: StalkerFixturePanelProps) {
  const threadId = thread?.id ?? `fixture-${tab}`;
  const [messages, setMessages] = useState<StalkerMessage[]>(() => {
    if (!thread) return createSeedMessages(tab);
    // Attach the picker to the same bundled answer in older local demos.
    return thread.messages.map(message =>
      tab === "agent" && message.id === "fixture-agent-msg-4" &&
      message.content === AGENT_SEED[3].content && !message.question
        ? { ...message, question: FORMAT_QUESTION }
        : message,
    );
  });
  const [value, setValue] = useState(thread?.draft ?? "");
  const [focused, setFocused] = useState(false);
  const [attachments, setAttachments] = useState<StalkerAttachment[]>(thread?.attachments ?? []);
  const [modelId, setModelId] = useState(thread?.modelId ?? FIXTURE_MODELS[0].id);
  const [voiceState, setVoiceState] = useState<StalkerVoiceState>("idle");
  const [status, setStatus] = useState<StalkerComposerStatus>("idle");
  const [errorMessage, setErrorMessage] = useState("");
  const [failNext, setFailNext] = useState(false);
  const [lastSend, setLastSend] = useState<StalkerSendPayload | null>(null);
  const [notice, setNotice] = useState("Idle · fixture only");
  const [awayFromLatest, setAwayFromLatest] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const nearBottomRef = useRef(thread?.scrollTop == null);
  const jumpFrameRef = useRef<number | null>(null);
  const jumpingRef = useRef(false);
  const followFrameRef = useRef<number | null>(null);
  const lastFollowPosition = useRef<number | null>(null);
  const didInitialAnchor = useRef(false);
  const chunkTimerRef = useRef<number | null>(null);
  const arrivalTimerRef = useRef<number | null>(null);
  const releaseStartTimerRef = useRef<number | null>(null);
  const completionTimerRef = useRef<number | null>(null);
  const failTimerRef = useRef<number | null>(null);
  const startTimerRef = useRef<number | null>(null);
  const progressTimersRef = useRef<number[]>([]);
  const runIdRef = useRef(0);
  const activeTurnRef = useRef<ActiveTurn | null>(null);
  const nextMessageSeqRef = useRef(Math.max(messages.length,...messages.map(m=>Number(m.id.match(/-msg-(\d+)$/)?.[1]??0))));
  const nextAttachmentIdRef = useRef(1);
  const snapshotRef=useRef({messages, draft:value,attachments,modelId,scrollTop:thread?.scrollTop??null});
  const [unread, setUnread] = useState(tab === "agent" && thread?.unread === true);
  const pendingSave = useRef<number | null>(null);
  const unreadRef = useRef(unread);
  const saveAgent = () => {
    pendingSave.current = null;
    saveLocal(AGENT_KEY, {
      id: "fixture-agent", title: "Agent", pinned: false, updatedAt: Date.now(),
      ...snapshotRef.current, unread: unreadRef.current,
      scrollTop: scrollRef.current?.scrollTop ?? snapshotRef.current.scrollTop,
    });
  };
  const publishSnapshot = () => {
    if (tab === "agent") {
      // Coalesce scroll and stream events. Flush the latest snapshot on reload.
      if (pendingSave.current === null) pendingSave.current = window.setTimeout(saveAgent, 120);
    } else onSnapshot?.(threadId, snapshotRef.current);
  };
  useEffect(() => {
    if (tab !== "agent") return;
    const flush = () => {
      if (pendingSave.current !== null) window.clearTimeout(pendingSave.current);
      saveAgent();
    };
    window.addEventListener("pagehide", flush);
    return () => {
      window.removeEventListener("pagehide", flush);
      if (pendingSave.current !== null) window.clearTimeout(pendingSave.current);
      pendingSave.current = null;
    };
  }, [tab]);
  useLayoutEffect(() => {
    unreadRef.current = unread;
    snapshotRef.current = { ...snapshotRef.current, messages, draft: value, attachments, modelId };
    publishSnapshot();
  }, [messages, value, attachments, modelId, unread]);
  useLayoutEffect(()=>{
    if(thread?.scrollTop!=null&&scrollRef.current){
      scrollRef.current.scrollTop=thread.scrollTop;
      didInitialAnchor.current=true;
      const el=scrollRef.current;
      nearBottomRef.current=el.scrollHeight-el.clientHeight-el.scrollTop<64;
      setAwayFromLatest(!nearBottomRef.current);
    }
  },[]);


  // One local finding per Agent session, even if the user switches away.
  const delivered = messages.some(message => message.id === "studio-finding");
  const startedTyping = tab === "agent" && (!!value || messages.length > AGENT_SEED.length);
  const [scheduled, setScheduled] = useState(false);
  const canRead = () => {
    const panel = scrollRef.current?.closest("[data-stalker-panel]");
    return !!panel && !panel.closest("[inert]") && !document.hidden;
  };
  useEffect(() => {
    if (startedTyping) setScheduled(true);
  }, [startedTyping]);
  useEffect(() => {
    if (!scheduled || delivered) return;
    const timer = window.setTimeout(() => {
      setMessages(prev => [...prev, {
        id: "studio-finding", taskId: "studio", role: "assistant", status: "completed",
        content: "The east studio fits all eight participants. The west room only seats six, according to the demo room list.",
      }]);
      setUnread(!canRead() || !nearBottomRef.current);
    }, 6000);
    return () => window.clearTimeout(timer);
  }, [scheduled, delivered]);

  const clearTimers = () => {
    if (arrivalTimerRef.current !== null) {
      window.clearInterval(arrivalTimerRef.current);
      arrivalTimerRef.current = null;
    }
    if (releaseStartTimerRef.current !== null) {
      window.clearTimeout(releaseStartTimerRef.current);
      releaseStartTimerRef.current = null;
    }
    if (chunkTimerRef.current !== null) {
      window.clearInterval(chunkTimerRef.current);
      chunkTimerRef.current = null;
    }
    if (completionTimerRef.current !== null) {
      window.clearTimeout(completionTimerRef.current);
      completionTimerRef.current = null;
    }
    if (failTimerRef.current !== null) {
      window.clearTimeout(failTimerRef.current);
      failTimerRef.current = null;
    }
    if (startTimerRef.current !== null) {
      window.clearTimeout(startTimerRef.current);
      startTimerRef.current = null;
    }
    for (const timer of progressTimersRef.current) {
      window.clearTimeout(timer);
    }
    progressTimersRef.current = [];
  };

  useEffect(
    () => () => {
      runIdRef.current += 1;
      clearTimers();
      if (jumpFrameRef.current !== null) cancelAnimationFrame(jumpFrameRef.current);
      if (followFrameRef.current !== null) cancelAnimationFrame(followFrameRef.current);
    },
    [],
  );

  const stopFollowing = () => {
    if (followFrameRef.current !== null) cancelAnimationFrame(followFrameRef.current);
    followFrameRef.current = null;
    lastFollowPosition.current = null;
  };

  const followBottom = () => {
    const element = scrollRef.current;
    if (!element || !nearBottomRef.current || jumpingRef.current) return;
    const target = Math.max(0, element.scrollHeight - element.clientHeight);
    if (target <= 0) return;
    if (!didInitialAnchor.current || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      element.scrollTop = target;
      didInitialAnchor.current = true;
      return;
    }
    if (Math.abs(target - element.scrollTop) < 1 || followFrameRef.current !== null) return;
    const frame = () => {
      if (!nearBottomRef.current || jumpingRef.current) {
        stopFollowing();
        return;
      }
      const nextTarget = Math.max(0, element.scrollHeight - element.clientHeight);
      const difference = nextTarget - element.scrollTop;
      const next = Math.abs(difference) < 2
        ? nextTarget
        : element.scrollTop + difference * 0.28;
      // Use the actual browser-clamped position to distinguish our glide from a gesture.
      element.scrollTop = next;
      lastFollowPosition.current = element.scrollTop;
      if (Math.abs(nextTarget - element.scrollTop) < 1) {
        followFrameRef.current = null;
      } else {
        followFrameRef.current = requestAnimationFrame(frame);
      }
    };
    followFrameRef.current = requestAnimationFrame(frame);
  };

  useLayoutEffect(() => {
    followBottom();
  }, [messages, active]);

  useEffect(() => {
    if (typeof ResizeObserver === "undefined") return;
    const scrollElement = scrollRef.current;
    const contentElement = contentRef.current;
    if (!scrollElement || !contentElement) return;
    const observer = new ResizeObserver(followBottom);
    observer.observe(scrollElement);
    observer.observe(contentElement);
    return () => observer.disconnect();
  }, []);

  const runGeneration = (
    turn: ActiveTurn,
    shouldFail: boolean,
    nextNotice: string,
  ) => {
    clearTimers();
    const runId = ++runIdRef.current;
    const reply = buildSyntheticReply(tab, turn.payload.text);
    const chunks = splitIntoChunks(reply.content);
    const isSearchDemo = reply.demoKind === "search";
    const isDemo = isSearchDemo || reply.demoKind === "rich";
    const completionDelay = isDemo ? 2400 : 950;
    const contentStartDelay = isSearchDemo ? 1000 : 0;
    // Separate simulated incoming model chunks from presentation. A small
    // reservoir smooths bursty arrival into a measured stream of words.
    const arrivalTicks = Math.max(1, Math.floor((completionDelay - contentStartDelay - 420) / 44));
    let arrivalTick = 0;
    let received = 0;
    let revealed = 0;
    setStatus("generating");
    setErrorMessage("");
    setNotice(nextNotice);
    setMessages((previous) =>
      previous.map((message) =>
        message.id === turn.assistantId
          ? {
              ...message,
              content: "",
              status: "generating",
              progress: isSearchDemo ? "searching" : undefined,
              sources: undefined,
            }
          : message,
      ),
    );
    if (isSearchDemo) {
      const readingTimer = window.setTimeout(() => {
        if (runIdRef.current !== runId) return;
        setMessages((previous) =>
          previous.map((message) =>
            message.id === turn.assistantId
              ? { ...message, progress: "reading" }
              : message,
          ),
        );
      }, 550);
      const readyTimer = window.setTimeout(() => {
        if (runIdRef.current !== runId) return;
        setMessages((previous) =>
          previous.map((message) =>
            message.id === turn.assistantId
              ? {
                  ...message,
                  progress: "ready",
                  sources: reply.sources,
                }
              : message,
          ),
        );
      }, 1100);
      progressTimersRef.current.push(readingTimer, readyTimer);
    }
    const startChunking = () => {
      if (runIdRef.current !== runId) return;
      arrivalTimerRef.current = window.setInterval(() => {
        if (runIdRef.current !== runId) return;
        arrivalTick += 1;
        received = Math.min(chunks.length, Math.ceil((arrivalTick / arrivalTicks) * chunks.length));
        if (received === chunks.length && arrivalTimerRef.current !== null) {
          window.clearInterval(arrivalTimerRef.current);
          arrivalTimerRef.current = null;
        }
      }, 44);

      const release = () => {
        if (runIdRef.current !== runId) return;
        const queued = received - revealed;
        if (queued <= 0) return;
        // Normally one word per beat. Catch up a little only if the reservoir
        // grows; never paint the complete buffered response in one jump.
        const take = queued > 8 ? 2 : 1;
        const end = Math.min(received, revealed + take);
        const piece = chunks.slice(revealed, end).join("");
        revealed = end;
        setMessages((previous) =>
          previous.map((message) =>
            message.id === turn.assistantId
              ? { ...message, content: message.content + piece }
              : message,
          ),
        );
        if (revealed === chunks.length && chunkTimerRef.current !== null) {
          window.clearInterval(chunkTimerRef.current);
          chunkTimerRef.current = null;
        }
      };
      releaseStartTimerRef.current = window.setTimeout(() => {
        releaseStartTimerRef.current = null;
        release();
        chunkTimerRef.current = window.setInterval(release, 32);
      }, 92);
    };
    if (contentStartDelay > 0) {
      startTimerRef.current = window.setTimeout(() => {
        startTimerRef.current = null;
        startChunking();
      }, contentStartDelay);
    } else {
      startChunking();
    }

    const finishAfterDrain = () => {
      if (runIdRef.current !== runId) return;
      if (revealed < chunks.length) {
        completionTimerRef.current = window.setTimeout(finishAfterDrain, 32);
        return;
      }
      clearTimers();
      setMessages((previous) =>
        previous.map((message) =>
          message.id === turn.assistantId
            ? {
                ...message,
                content: reply.content,
                status: "completed",
                progress: isSearchDemo ? "ready" : undefined,
                sources: reply.sources,
              }
            : message,
        ),
      );
      setStatus("idle");
      setNotice(
        isDemo
          ? "Local demo reply completed — synthetic, no network."
          : "Mock reply completed — composer settled idle.",
      );
      activeTurnRef.current = null;
    };
    completionTimerRef.current = window.setTimeout(finishAfterDrain, completionDelay);
    if (shouldFail) {
      failTimerRef.current = window.setTimeout(() => {
        if (runIdRef.current !== runId) return;
        clearTimers();
        setMessages((previous) =>
          previous.map((message) =>
            message.id === turn.assistantId
              ? { ...message, status: "error", progress: undefined }
              : message,
          ),
        );
        setStatus("error");
        setErrorMessage(
          "Demo failure: the fixture reply could not be generated.",
        );
        setNotice("Mock send failed — Retry or Restore draft.");
      }, 650);
    }
  };

  const handleSend = (payload: StalkerSendPayload) => {
    if (status === "generating") return;
    const activeElement = document.activeElement;
    if (activeElement instanceof HTMLElement) activeElement.blur();
    setFocused(false);
    onFocusChange(tab, false);
    const shouldFail = failNext;
    if (shouldFail) setFailNext(false);
    setLastSend(payload);
    setValue("");
    setAttachments([]);
    setVoiceState("idle");
    const userId = `${threadId}-msg-${++nextMessageSeqRef.current}`;
    const assistantId = `${threadId}-msg-${++nextMessageSeqRef.current}`;
    const turn: ActiveTurn = { userId, assistantId, payload };
    activeTurnRef.current = turn;
    setMessages((previous) => [
      ...previous,
      {
        id: userId,
        role: "user",
        content: payload.text,
        status: "completed",
        ...(payload.attachments.length > 0
          ? { attachments: payload.attachments }
          : {}),
      },
      {
        id: assistantId,
        role: "assistant",
        content: "",
        status: "generating",
        streamed: true,
      },
    ]);
    runGeneration(
      turn,
      shouldFail,
      "Mock reply started (local timer, no model call).",
    );
  };

  const handleStop = () => {
    runIdRef.current += 1;
    clearTimers();
    const turn = activeTurnRef.current;
    if (turn) {
      setMessages((previous) =>
        previous.map((message) =>
          message.id === turn.assistantId
            ? { ...message, status: "stopped", progress: undefined }
            : message,
        ),
      );
    }
    setStatus("idle");
    setNotice("Stopped mock reply (demo).");
  };

  const handleRetry = () => {
    const turn = activeTurnRef.current;
    if (!turn) return;
    const shouldFail = failNext;
    if (shouldFail) setFailNext(false);
    runGeneration(turn, shouldFail, "Retrying mock send (demo).");
  };

  const handleRestoreDraft = () => {
    runIdRef.current += 1;
    clearTimers();
    const turn = activeTurnRef.current;
    if (turn) {
      setMessages((previous) =>
        previous.filter(
          (message) =>
            message.id !== turn.userId && message.id !== turn.assistantId,
        ),
      );
      setValue(turn.payload.text);
      setAttachments([...turn.payload.attachments]);
      activeTurnRef.current = null;
    } else if (lastSend) {
      setValue(lastSend.text);
      setAttachments([...lastSend.attachments]);
    }
    setErrorMessage("");
    setStatus("idle");
    setNotice("Draft restored from last failed send (demo).");
  };

  const handleAttach = (files: File[]) => {
    const added: StalkerAttachment[] = files.map((file) => ({
      id: `${threadId}-attachment-${Date.now()}-${nextAttachmentIdRef.current++}`,
      name: file.name || "fixture-file",
      sizeBytes: file.size,
      kind: file.type || "application/octet-stream",
    }));
    setAttachments((previous) => [...previous, ...added]);
    setNotice(
      `Added ${added.length} fixture attachment${added.length === 1 ? "" : "s"} (no upload).`,
    );
  };

  const handleRemoveAttachment = (attachmentId: string) => {
    setAttachments((previous) =>
      previous.filter((attachment) => attachment.id !== attachmentId),
    );
    setNotice("Removed fixture attachment.");
  };

  const handleVoiceStart = () => {
    setVoiceState("listening");
    setNotice("Mock listening started — no speech backend.");
  };

  const handleVoiceCancel = () => {
    setVoiceState("idle");
    setNotice("Mock listening cancelled — draft unchanged.");
  };

  const handleScroll = () => {
    const element = scrollRef.current;
    if (!element || jumpingRef.current) return;
    snapshotRef.current={...snapshotRef.current,scrollTop:element.scrollTop};
    publishSnapshot();
    if (lastFollowPosition.current !== null) {
      if (Math.abs(element.scrollTop - lastFollowPosition.current) <= 2) return;
      stopFollowing();
    }
    const nearBottom =
      element.scrollHeight - element.scrollTop - element.clientHeight < 64;
    nearBottomRef.current = nearBottom;
    if (nearBottom && canRead()) setUnread(false);
    setAwayFromLatest(!nearBottom);
  };

  const cancelJump = () => {
    stopFollowing();
    if (!jumpingRef.current) return;
    if (jumpFrameRef.current !== null) cancelAnimationFrame(jumpFrameRef.current);
    jumpFrameRef.current = null;
    jumpingRef.current = false;
    handleScroll();
  };

  const handleReaderGesture = () => {
    stopFollowing();
    // On a real scroll gesture the subsequent scroll event owns the anchor.
    nearBottomRef.current = false;
    cancelJump();
  };

  const handleJumpToLatest = () => {
    const element = scrollRef.current;
    if (!element) return;
    cancelJump();
    nearBottomRef.current = true;
    setAwayFromLatest(false);
    setUnread(false);
    if (element.scrollHeight <= element.clientHeight) return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      element.scrollTop = element.scrollHeight - element.clientHeight;
      return;
    }
    // Bound jump duration independently of total scroll distance, and avoid
    // mistaking intermediate programmatic scroll events for a reader gesture.
    const from = element.scrollTop;
    let started: number | null = null;
    jumpingRef.current = true;
    const frame = (now: number) => {
      started ??= now;
      const t = Math.min(1, (now - started) / 320);
      const eased = 1 - (1 - t) ** 3;
      const target = Math.max(0, element.scrollHeight - element.clientHeight);
      element.scrollTop = from + (target - from) * eased;
      if (t < 1) {
        jumpFrameRef.current = requestAnimationFrame(frame);
      } else {
        element.scrollTop = target;
        jumpingRef.current = false;
        jumpFrameRef.current = null;
        nearBottomRef.current = true;
        setAwayFromLatest(false);
      }
    };
    jumpFrameRef.current = requestAnimationFrame(frame);
  };

  const label = TAB_LABELS[tab];

  return (
    <div
      id={tab === "agent" || selectedChat ? `stalker-panel-${tab}` : `stalker-panel-${threadId}`}
      className="stalker-panel"
      role="tabpanel"
      aria-labelledby={`stalker-tab-${tab}`}
      aria-hidden={active ? undefined : "true"}
      inert={active ? undefined : true}
      data-stalker-panel="true"
      data-thread-id={threadId}
      data-tab={tab}
      data-active={active ? "true" : "false"}
      data-unread={unread}
      data-status={status}
    >
      <div className="stalker-panel-scroll-region">
        <div
          ref={scrollRef}
          className="stalker-panel-scroll"
          data-testid={tab === "agent" || selectedChat ? `stalker-scroll-${tab}` : `stalker-scroll-${threadId}`}
          onScroll={handleScroll}
          onTouchMove={handleReaderGesture}
          onWheel={handleReaderGesture}
          onPointerDown={stopFollowing}
        >
          <div ref={contentRef} className="stalker-panel-content">
            <div
              className="stalker-fixture-demo"
              role="group"
              aria-label={`${label} demo fixture`}
            >
              <p className="stalker-fixture-note">
                Demo {label} fixture · synthetic and local — no network or model
                calls.
              </p>
              <details className="stalker-fixture-details">
                <summary>Fixture details</summary>
                <p className="stalker-fixture-status" aria-live="polite">
                  Demo state: <strong>{status}</strong>
                  {focused ? " · focused" : ""}
                  {voiceState === "listening" ? " · listening (mock)" : ""}
                  {attachments.length > 0
                    ? ` · ${attachments.length} fixture attachment${attachments.length === 1 ? "" : "s"}`
                    : ""}
                  {" · "}
                  {notice}
                </p>
                <div className="stalker-fixture-demo-controls">
                  <label className="stalker-fixture-toggle">
                    <input
                      type="checkbox"
                      checked={failNext}
                      onChange={(event) => setFailNext(event.target.checked)}
                    />
                    Fail next send (demo)
                  </label>
                  <span>
                    Replies settle in ~1s; search/markdown demos take ~2.4s. Stop
                    cancels.
                  </span>
                </div>
              </details>
            </div>

            <StalkerMessageFeed
              messages={messages}
              onChoose={(id, index) => {
                setMessages(previous => previous.map(message => {
                  const q = message.question;
                  if (message.id !== id || !q || q.selected !== undefined || !q.options[index]) return message;
                  return { ...message, question: { ...q, selected: index } };
                }));
              }}
              threadId={threadId}
              label={label}
            />
          </div>
        </div>

        {(awayFromLatest || unread) && (
          <button
            type="button"
            className="stalker-jump-to-latest"
            aria-label="Jump to latest"
            onClick={handleJumpToLatest}
          >
            {unread && <span className="activity-unread">New update</span>}
            <ChevronDown size={18} strokeWidth={2} aria-hidden="true" />
          </button>
        )}
      </div>

      <StalkerComposer
        placeholder={tab === "agent" ? "Message Agent" : undefined}
        value={value}
        onValueChange={setValue}
        onFocus={() => {
          setFocused(true);
          onFocusChange(tab, true);
        }}
        onBlur={() => {
          setFocused(false);
          onFocusChange(tab, false);
        }}
        attachments={attachments}
        onAttach={handleAttach}
        onRemoveAttachment={handleRemoveAttachment}
        models={FIXTURE_MODELS}
        selectedModelId={modelId}
        onModelSelect={setModelId}
        voiceState={voiceState}
        onVoiceStart={handleVoiceStart}
        onVoiceCancel={handleVoiceCancel}
        status={status}
        errorMessage={errorMessage}
        onSend={handleSend}
        onStop={handleStop}
        onRetry={handleRetry}
        onRestoreDraft={handleRestoreDraft}
      />
    </div>
  );
});
