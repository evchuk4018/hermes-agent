import { useEffect, useRef, useState } from "react";
import { StalkerComposer } from "./StalkerComposer";
import type {
  StalkerAttachment,
  StalkerComposerStatus,
  StalkerModelOption,
  StalkerSendPayload,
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

const PLACEHOLDER_MARKERS = Array.from({ length: 12 }, (_, index) =>
  String(index + 1).padStart(2, "0"),
);

export interface StalkerFixturePanelProps {
  tab: StalkerTab;
  active: boolean;
  onFocusChange: (tab: StalkerTab, focused: boolean) => void;
}

export function StalkerFixturePanel({
  tab,
  active,
  onFocusChange,
}: StalkerFixturePanelProps) {
  const [value, setValue] = useState("");
  const [focused, setFocused] = useState(false);
  const [attachments, setAttachments] = useState<StalkerAttachment[]>([]);
  const [modelId, setModelId] = useState(FIXTURE_MODELS[0].id);
  const [voiceState, setVoiceState] = useState<StalkerVoiceState>("idle");
  const [status, setStatus] = useState<StalkerComposerStatus>("idle");
  const [errorMessage, setErrorMessage] = useState("");
  const [failNext, setFailNext] = useState(false);
  const [lastSend, setLastSend] = useState<StalkerSendPayload | null>(null);
  const [notice, setNotice] = useState("Idle · fixture only");
  const timerRef = useRef<number | null>(null);
  const nextAttachmentIdRef = useRef(1);

  useEffect(
    () => () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    },
    [],
  );

  const scheduleMockOutcome = (shouldFail: boolean) => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(
      () => {
        timerRef.current = null;
        if (shouldFail) {
          setStatus("error");
          setErrorMessage(
            "Demo failure: the fixture reply could not be generated.",
          );
          setNotice("Mock send failed — Retry or Restore draft.");
        } else {
          setStatus("idle");
          setNotice("Mock reply completed — composer settled idle.");
        }
      },
      shouldFail ? 650 : 950,
    );
  };

  const handleSend = (payload: StalkerSendPayload) => {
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
    setErrorMessage("");
    setStatus("generating");
    setNotice("Mock reply started (local timer, no model call).");
    scheduleMockOutcome(shouldFail);
  };

  const handleStop = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setStatus("idle");
    setNotice("Stopped mock reply (demo).");
  };

  const handleRetry = () => {
    const shouldFail = failNext;
    if (shouldFail) setFailNext(false);
    setErrorMessage("");
    setStatus("generating");
    setNotice("Retrying mock send (demo).");
    scheduleMockOutcome(shouldFail);
  };

  const handleRestoreDraft = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    if (lastSend) {
      setValue(lastSend.text);
      setAttachments(lastSend.attachments);
    }
    setErrorMessage("");
    setStatus("idle");
    setNotice("Draft restored from last failed send (demo).");
  };

  const handleAttach = (files: File[]) => {
    const added: StalkerAttachment[] = files.map((file) => ({
      id: `fixture-attachment-${nextAttachmentIdRef.current++}`,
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

  const label = TAB_LABELS[tab];

  return (
    <div
      id={`stalker-panel-${tab}`}
      className="stalker-panel"
      role="tabpanel"
      aria-labelledby={`stalker-tab-${tab}`}
      aria-hidden={active ? undefined : "true"}
      inert={active ? undefined : true}
      data-stalker-panel="true"
      data-thread-id={`fixture-${tab}`}
      data-tab={tab}
      data-active={active ? "true" : "false"}
      data-status={status}
    >
      <div
        className="stalker-panel-scroll"
        data-testid={`stalker-scroll-${tab}`}
      >
        <div
          className="stalker-fixture-demo"
          role="group"
          aria-label={`${label} demo fixture`}
        >
          <p className="stalker-fixture-note">
            Stalker {label} fixture · demo only — no backend, model, network, or
            speech calls.
          </p>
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
            <span>Fake reply settles after ~1s; Stop cancels.</span>
          </div>
        </div>

        <div
          className="stalker-fixture-placeholder"
          aria-label={`${label} synthetic placeholder content`}
        >
          {PLACEHOLDER_MARKERS.map((number) => (
            <p className="stalker-fixture-marker" key={number}>
              {label} / {number}
            </p>
          ))}
        </div>
      </div>

      <StalkerComposer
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
}
