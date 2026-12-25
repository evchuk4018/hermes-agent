# Stalker — product specification

**Status:** working product specification and delivery plan (not an implemented feature list).  
**Foundation:** [Hermes Agent](https://github.com/NousResearch/hermes-agent), retained as the upstream runtime. Stalker replaces the user-facing experience, extends Hermes only where necessary, and keeps it easy to update upstream. The fork's repository name may remain `hermes-agent`.

**Latest reference and owner feedback:** [UI reference update 02](reference-update-02.md) supersedes the earlier usage-limit chip styling and provisional accent, and defines final high-priority motion/performance review.

## 1. Product vision

A Jarvis-like personal assistant: exceptionally polished mobile interaction, useful initiative, persistent memory and work that continues without the user maintaining a conversation. It is also a general-purpose chat application, so casual questions and homework do not clutter the personal assistant's ongoing responsibilities. The long-term product is self-hostable, open, and provider-neutral. V1 is an on-demand, interactive PWA prototype; always-on execution is a later deployment milestone rather than a requirement for the first UI delivery.

**Design priorities:** fidelity to the supplied recordings; responsive, tactile micro-interactions; native-feeling mobile keyboard behavior; obvious system state; minimal clutter; user choice over providers; no fabricated status or capabilities. Do not reuse the stock Hermes UI. Keep the runtime, not the visual design.

## 2. Information architecture

Exactly **two primary destinations** in a bottom navigation bar:

| Tab | Purpose | Session model |
| --- | --- | --- |
| **Agent** (home/default) | Persistent personal assistant, proactive discovery, delegated work, tools and active tasks | One ongoing personal conversation; notifications can arrive outside a foreground turn |
| **Chat** | Ordinary independent conversations for homework, research, analysis, documents and code experiments | Multiple searchable, titled chat threads with history and attachments |

Activity/tasks, settings, memory and provider configuration are screens, sheets or drawers accessed from these destinations, **not extra bottom tabs**. Navigation must preserve each tab's scroll, composer draft and session identity. Drawer opens by a rightward swipe from the left edge and closes with a leftward swipe; buttons provide accessible alternatives. Avoid hijacking normal horizontal scroll or browser back gestures.

### Agent surface

- Default launch lands on a full-height continuous messaging view. Incoming proactive findings are delivered into this conversation; multiple short messages and appropriate structured cards are supported. Keep history, reply context and unread state. Notifications only for relevant outcomes.
- Agent can use authorized connected apps, initiate approved work, create/manage recurring and one-time tasks, research proactively in the background, and delegate coding jobs. It is not an omniscient or continuously-inferencing model.
- Activity surface shows task name, status (queued, working, needs approval/input, completed, failed, cancelled), current step/last update, related links/artifacts and actionable controls: inspect, approve where appropriate, pause/cancel, retry. Use persisted job data, never invented progress. Tasks can continue when app closes in the final deployment.
- Agent can find and read normal-chat history, summaries and explicitly accessible attachments using scoped tools; can write durable memory from relevant user-authorized context. Do not copy every conversation into the agent's prompt or expose private data to unrelated contexts.
- Proactive discovery: wake on authorized events/timers, evaluate existing goals/interests, perform narrowly scoped public/authorized read-only research, compare to previous findings, verify relevance and timeliness, notify only useful new results. Deduplicate, stop completed watches, honor quiet hours and disabled sources. Never discover or act on unrelated mailbox records without consent.

### Chat surface

- Create, search, open, rename and delete separate chats; auto-summarize/titles with provenance and preserve original turns; persist attachments. Drawer shows history and supports the swipes above. Resume at the correct conversation.
- Standard rich-text assistant replies, markdown, code blocks, LaTeX, tables, links/citations, source and tool-progress summaries, rendered files, copy/retry/stop actions where relevant. User messages appear as right-aligned bubbles; assistant messages are left-aligned flowing content on the canvas.
- Chat may search the web, run isolated Python/code, create PDFs and other files, research, use approved tools, read available history/files and propose/write memory under the same access controls. It **does not** autonomously create/manage recurring proactive tasks and **does not** have the interactive cloud-browser/computer tool. If a task needs those capabilities, explain or offer to hand off to Agent only with user intent.
- Both tabs have consistent visual language. Shared memory and files are deliberately accessible across the two modes where authorized; each thread's working context and tool authority remain separate.

## 3. Reference-driven UI

Mobile is primary: iPhone now and Android later. Default dark theme, nearly black background, soft charcoal surfaces, restrained typography, crisp iconography and compact controls; user message bubble and active send/accent color are a **pinkish shade**, not the reference green. Theme/accent editable in settings. Keep contrast, touch targets (at least 44 CSS px where practical), readable text and focus accessibility. Owner replaced the earlier provisional neon pink with the exact flat swatch from the Dec 25 screenshot: **#E978A9** (RGB 233,120,169) for all interface pink accents. Keep the frog green (**#ABCF11** sampled from the earlier green reference), independently of the accent. Light theme remains a review decision. No gratuitous extra dashboards, cards or inputs.

### Verified reference: standard chat composer, 15.45-second mobile recording

The recording was reviewed as a sequence, not a static mockup. Crops below show only UI controls; private conversation content is intentionally omitted. The reference has more than two nav icons; Stalker will implement the **two** requested destinations while preserving the compact visual treatment. Four additional recordings were subsequently reviewed; see [UI reference update 02](reference-update-02.md) for current normal chip, inset button, neon pink, dictation, search, drawer and project/source interactions. Agent-specific details not captured remain provisional.

| Idle composer and nav | Expanded composer with native keyboard |
| --- | --- |
| <img src="references/composer-idle.png" alt="Collapsed rounded composer with plus and microphone above pill-style navigation" width="340"> | <img src="references/composer-focused.png" alt="Expanded text composer with attachment control, model selector, microphone, send and native keyboard" width="340"> |

**Observed sequence:** in the normal chat, the resting message bar is a low rounded charcoal capsule above the bottom navigation; plus left, message placeholder, mic right. On tap it expands into a larger rounded surface above the native keyboard. Text entry occupies the top row, plus/provider chip/mic/send occupy the bottom row. Send appears when text is present. Keyboard occupies its native space; navigation is hidden while typing. When sent, the keyboard dismisses, the right-side user bubble is inserted, assistant generation starts (small active indicator and stop control), then assistant text streams; the composer settles back to the resting bar. Preserve continuity and smooth size transitions rather than flashing between unrelated layouts. The reference's model chip is a cue for provider/model selection, not a reason to hardcode its proprietary model name.

### UI acceptance checklist

- Matched compact idle, focused, multiline, attachment, dictation, send, generating/stop and error states; plus/mic/select/send controls have clear actual functions or clearly labeled prototype state.
- Composer stays anchored above native keyboard and visible at narrow widths, landscape and iOS/Android safe areas. Text grows to a bounded height and then scrolls; draft preserved on blur or tab change. No clipped actions, black accessory gap, invisible text, layout jumping, or duplicate send; empty sends disabled.
- Message appearance, timestamps/reply affordances, streaming indicator, content actions, swipe drawer transitions, spring-like expansion, scroll-to-latest and readable history follow videos. Respect reduced-motion and offer non-gesture controls.
- Two-tab bottom nav has a pill-like selected state, safe-area padding, preserves each context, no unrelated feature tabs. Tap and gesture feedback should be subtle and consistent.
- Voice-to-text is first-class: tap mic, visible listening/recording state, cancel/confirm, transcription inserts into draft for editing; no automatic submission merely from speech. Handle denied permission, unsupported platform, failure and keyboard dictation fallback.
- PWA installability, service worker/app manifest, fullscreen/standalone behavior, safe areas, offline state/reconnect and mobile push notification delivery. Android vibration/haptics where the browser/OS supports it and settings allow; gracefully degrade on unsupported iOS browsers. Verify actual platform capabilities; do not claim push or haptics work merely because a button exists.
- Web search/source links, attachment handling, PDF/code results and activity/approval cards render in the appropriate mode; no debug or hidden runtime jargon in primary UI.

## 4. Tools and capabilities

| Tool or behavior | Agent | Chat |
| --- | --- | --- |
| Web search/fetch, source citations | Yes | Yes |
| File/attachment access, document/PDF generation, dataset analysis and isolated Python | Yes | Yes |
| Read normal past chats, summaries, history and approved memory | Yes | Yes (own/readable context) |
| User-authorized Gmail, Calendar, Drive, GitHub and extensible integrations | Yes | Subject to scoped per-tool permissions |
| Set recurring reminders/watches, proactive discovery and event triggers | Yes | No |
| Interactive browser on dedicated Linux computer, appropriate takeover | Yes | No |
| Spawn scoped coding agents, inspect job output and propose changes | Yes | Only on explicitly requested, approved work; no autonomous recurring delegation |
| Shopping/product research and cart preparation when explicitly requested | Yes | Research only; no independent purchase authority |

Examples to validate: watch for a specified email and alert on actual receipt (not repeatedly query unrelated mail); find an approved Drive file; research a product and compare sources; prepare a shopping workflow without paying or sending unapproved communications; run a Python script and return a PDF in Chat; delegate an approved GitHub coding issue and show its progress. External communications, purchases, irreversible changes and credential grants require appropriate explicit approval. Store/read only information needed for the task.

## 5. Open, provider-neutral architecture

**Non-negotiable:** no exclusive provider dependency for reasoning, coding, search, speech, embeddings or tool execution. Hermes already provides model/provider, gateway, cron, session and memory primitives; audit/reuse its actual APIs before inventing a parallel backend. Providers are configurable through settings and documented config including custom base URLs, model IDs, available features and credential references. Actual availability is checked, not assumed.

- Models: support native/API-compatible integrations for OpenAI (including supported ChatGPT account integration where available and explicitly authorized), DeepSeek, Anthropic Claude, OpenAI-compatible local/remote endpoints (e.g. Ollama/vLLM) and other Hermes-supported providers. No scraped login/session cookies or undocumented consumer-account APIs. Separate default Agent/Chat models, coding model, optional compacting/classifier model, per-task controls and fallbacks. Display actual provider/model and token/cost estimates; no silent switch to a billable provider.
- Search: separate search adapter from model adapter. Allow local/self-hosted search, Brave, Tavily, DeepSeek web search or other approved engines, independent of the chat model. Track provenance, error/fallback and privacy; never send private conversations as search terms unnecessarily. Document which capabilities each adapter actually supports.
- Speech: pluggable speech-to-text (browser, local or hosted); do not require a paid account to use available native dictation. Device permission and consent.
- Runtime: model adapters/tooling behind stable typed interfaces; isolated execution for Python, file generation, coding and browser with explicit allowed workspace/network; Hermes worker/gateway behind authenticated API. A tool registry defines allowed tools per mode and reason for denial. Model output never grants itself credentials or changes its own permission boundary.
- Memory: leverage Hermes durable memory, skills, sessions and searchable history; add shared user-level facts/preferences, separate thread summaries, active goals/watch state, timestamps/provenance/confidence and edit/delete controls. Keep originals, handle contradictions and explicit corrections, deduplicate and avoid stale or invasive inference; memory consolidation is not training a model.
- Job system: durable inbound events, scheduler with one-time/recurrent timezone-aware jobs, run receipts, idempotent operations, pause/cancel/restart recovery, budget/rate limits, durable notification outbox, activity history. Separate model wake from scheduler. No infinite looping/repeated alerts. Ingress webhooks verified and narrowly scoped.
- Credentials stored server-side outside the repo, encrypted where practical; scoped OAuth/token broker, separate read/write rights, revocation and audit log. Guard against prompt injection from web/email/attachments. Keep sensitive user files and raw recordings private; publish only intentional sanitized UI references. No credentials in client bundles, logs, model prompts, screenshots, commits or issues. Fail closed when an approval is absent.

## 6. Deployment plan

**Interactive V1:** private, responsive PWA UI with fixture/demo state clearly identified; add actual messaging only once a backend or supported API is configured and tested. If feasible use ChatGPT Sites for the private hosted interface and on-demand HTTP features. Sites' Worker runtime can serve the frontend and lightweight request handlers; it is not a Linux host for the full Hermes daemon or a browser desktop. Do not pretend a demo is an always-on agent. If the chosen hosting model cannot support a feature, document the exact limitation and test the alternative.

**Final deployment:** user's own Linux homelab, roughly 4 GiB RAM, a couple of CPU cores, browser and persistent storage; hardware/access to be supplied later. Run Hermes gateway/agent service plus optional isolated worker/container/browser, reverse proxy over authenticated HTTPS (private network by default), durable state/backup, jobs/outbox and PWA backend. Remote LLM APIs initially; large local LLM inference is not assumed on this machine. Keep memory/disk/worker concurrency bounded; lazy-start heavyweight jobs, monitor usage/restarts. Connect additional providers, search services and tools as config, not UI forks. Verify memory and jobs survive service restart and actual mobile notification delivery when foreground/background behavior is ready.

## 7. Implementation sequence (small individually approved issues)

First epic: **Bring the mobile UI over faithfully**. No mega-PR. Start with one component at a time and keep changes small enough to compare against the actual reference.

| Slice | Scope | Review artifact |
| --- | --- | --- |
| 01 | Chat composer: resting/focused/draft/send/streaming stop, keyboard and safe area | Side-by-side idle/focused screenshots and short send-transition GIF |
| 02 | Two-tab bottom navigation and shared mobile shell: home Agent/Chat; selected pill, keyboard visibility, tab state | Mobile screenshots and tab transition recording |
| 03 | Chat message rendering: right pink bubbles, left streaming answer, rich content/actions, scroll | Screenshot plus stream/scroll GIF |
| 04 | Drawers and normal chat history: swipe right open/left close; history search, summaries, new chat | GIF of gestures and moving across threads |
| 05 | Agent interface and Activity: ongoing chat, task cards, state and approvals; inspect/cancel; references for agent screens required | Screenshot/animation against available agent video |
| 06 | Visual customization and mobile polish: accent settings, reduced motion, responsive behavior, voice transcription UX | Mobile screenshots, dictation state and accessibility checks |
| 07 | PWA prototype install/mobile validation and private preview | Install/open offline and mobile view evidence |
| Later | Hermes-backed messaging, files/Python/PDF, memory/history bridge, configurable providers/search, connector authorization, coding workers, event/timer discovery and push delivery | Each a separately planned, approved issue; real end-to-end tests on target deployment |

Approval gate: issue request from owner → file issue → read-only code/architecture/reference analysis and draft a bounded plan → obtain explicit owner approval → only then send approved plan to DeepSeek/OpenCode or perform development. Do not invoke paid coding agents or write implementation merely because a spec, issue or suggestion exists. Documentation/issue filing is authorized when requested; implementation remains separately gated. Never purchase credits or top up without owner action. Stop if credits are exhausted or scope changes. No new unrelated features, no direct main-branch code changes unless approved; use issue branches and reviewable PRs.

### Definition of done and review loop

For every approved change, DeepSeek/OpenCode is the implementation worker, not the design authority. The supervising assistant gives concrete reference frames, UI measurements/behavior, style tokens and scope; inspects the actual rendered result and tests the user-facing action. Compare to the relevant recordings on phone-sized viewports (e.g. 390×844 and a narrow Android-sized width), inspect desktop separately. If incomplete or visually off, give specific corrective feedback and iterate within the approved task and remaining credits (bounded Ralph-style loop). Do not ship a developer's claim of completion unverified. When good enough, deliver a rendered screenshot or GIF as appropriate, test results, issue/PR link and known limitations. Show progress when it matters, not every internal call. Ask for approval before beginning a new slice; pause if the relevant reference is missing or material scope change would be needed.

**Final priority: motion and performance polish.** After all UI slices are assembled, run a separate, explicitly approved measured performance pass: baseline, ambitious challenges with encouragement, multiple regression-safe iteration cycles, actual timing and frame evidence, no invented speedups. See [reference update 02](reference-update-02.md).

## 8. MVP verification

- Launch the PWA on a phone, Agent selected by default; switch Chat and back without losing thread/draft.
- Send, type, dictate, edit, attach, scroll and stop generation; no keyboard-obscured composer; compare states against reference.
- New/search/resume normal chats; summaries/attachments available to the Agent through explicit tool access.
- Open Activity, view true job state and approved action controls. Later, watch a specified event after app closes; verify one relevant push and persisted result.
- Configure and switch at least two independent model adapters and two independent search adapters without code changes. Verify errors and no silent paid fallback. Never use live credentials in fixture tests.
- Run scoped Python/PDF from Chat, browser only from Agent, and verify mode-specific restriction on recurring tasks at server policy boundary.
- On target server restart, recover jobs and memory; verify credentials absent from client/public repo, access revocation, explicit external-action approval, safe notifications and no duplicate side effect.

## 9. Sources and open decisions

- Owner's requirements dictated Dec 24, 2026; upstream Hermes public documentation at [Hermes Agent](https://github.com/NousResearch/hermes-agent) and [developer architecture](https://hermesagent.com/docs/developer-guide/architecture).
- Design research document, *Always-on AI Agent — Research and Technical Design* (Dec 24, 2026), informed runtime decisions. This README is the product-specific source of truth. Private source documents/recordings are not published.
- Reference clip `ScreenRecording_12-24-2026 22-15-09_1.mp4`: standard chat composer and send/stream sequence; sanitized crops committed above. Four additional reference clips have been reviewed and notes recorded in [UI reference update 02](reference-update-02.md). Some earlier Gmail uploads remain unavailable and dedicated Agent Activity frames may still be needed.
- Open decisions: exact pink shade/theme tokens, remaining video-derived screen layout, provider default selection, actual server address/auth, push registration, voice transcription implementation, notification cadence and quiet hours, what specific integrations receive access, and preview hosting compatibility. Confirm all before expanding implementation scope.
