import { useDictation } from "./use-dictation";
import { VoiceBar } from "./VoiceBar";
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type CSSProperties,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { ArrowUp, Mic, Plus, Square, X } from "lucide-react";
import type {
  StalkerComposerProps,
  StalkerModelOption,
  StalkerSendPayload,
} from "./types";
import { useStalkerKeyboardInset } from "./use-keyboard-inset";
import "./stalker-composer.css";

const MIN_TEXTAREA_HEIGHT = 24;
const MAX_TEXTAREA_HEIGHT = 132;

function formatModelOptionLabel(model: StalkerModelOption): string {
  return model.provider ? `${model.provider} · ${model.label}` : model.label;
}

function prefersExplicitSendControl(): boolean {
  if (typeof window === "undefined") return false;
  if (typeof window.matchMedia !== "function") return false;
  try {
    return window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  } catch {
    return false;
  }
}

type DockStyle = CSSProperties & {
  "--stalker-keyboard-inset": string;
};

export function StalkerComposer({
  value,
  onValueChange,
  onFocus,
  onBlur,
  attachments = [],
  onAttach,
  textOnly = false,
  sendDisabled = false,
  onRemoveAttachment,
  models = [],
  selectedModelId,
  onModelSelect,
  active = true,
  voiceState = "idle",
  onVoiceStart,
  onVoiceCancel,
  status = "idle",
  errorMessage,
  onSend,
  onStop,
  onRetry,
  onRestoreDraft,
  enterToSend,
  placeholder = "Send a message",
  className,
}: StalkerComposerProps) {
  const [focused, setFocused] = useState(false);
  const composingRef = useRef(false);
  const submitLockRef = useRef(false);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const keyboardInset = useStalkerKeyboardInset();

  const busy = status === "sending" || status === "generating";
  const voice = useDictation(textareaRef, active && !busy, onValueChange);
  const listening = voiceState === "listening";
  const hasText = value.trim().length > 0;
  const canSend =
    !sendDisabled && !busy && !listening && !voice.state && (hasText || attachments.length > 0);
  const expanded =
    !!voice.state ||
    focused ||
    hasText ||
    attachments.length > 0 ||
    listening ||
    status === "error";
  const shouldSubmitOnEnter = enterToSend ?? prefersExplicitSendControl();
  const selectedModel = selectedModelId ?? models[0]?.id ?? "";
  const selectedModelOption =
    models.find((model) => model.id === selectedModel) ?? models[0];
  const selectedModelTitle = selectedModelOption
    ? formatModelOptionLabel(selectedModelOption)
    : "";
  const selectedModelLabel = selectedModelOption?.label ?? "";

  useEffect(() => {
    const el = textareaRef.current;
    if (!active || !el) return;

    const resize = () => {
      el.style.height = "auto";
      const contentHeight = el.scrollHeight;
      if (contentHeight > 0) {
        const nextHeight = Math.min(
          Math.max(contentHeight, MIN_TEXTAREA_HEIGHT),
          MAX_TEXTAREA_HEIGHT,
        );
        el.style.height = `${nextHeight}px`;
        el.style.overflowY = contentHeight > MAX_TEXTAREA_HEIGHT ? "auto" : "hidden";
      } else {
        el.style.height = "";
        el.style.overflowY = "";
      }
    };

    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, [active, value, expanded]);

  useEffect(() => {
    if (!busy) submitLockRef.current = false;
  }, [busy]);

  useEffect(() => {
    submitLockRef.current = false;
  }, [value]);

  const attemptSend = () => {
    if (!canSend || submitLockRef.current) return;
    submitLockRef.current = true;
    const payload: StalkerSendPayload = {
      text: value,
      attachments: [...attachments],
      modelId: selectedModel || undefined,
    };
    onSend?.(payload);
    textareaRef.current?.blur();
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    attemptSend();
  };

  const handleChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    if (voice.state) return;
    voice.dismiss();
    onValueChange(event.target.value);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter") return;
    if (event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) return;
    if (
      composingRef.current ||
      event.nativeEvent.isComposing ||
      event.keyCode === 229
    ) {
      return;
    }
    if (!shouldSubmitOnEnter) return;
    event.preventDefault();
    attemptSend();
  };

  const handleFocus = () => {
    setFocused(true);
    onFocus?.();
  };

  const handleBlur = () => {
    setFocused(false);
    onBlur?.();
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget;
    const files = input.files ? Array.from(input.files) : [];
    if (files.length > 0) onAttach?.(files);
    input.value = "";
  };

  const dockStyle: DockStyle = {
    "--stalker-keyboard-inset": `${keyboardInset}px`,
  };

  const keepTextareaFocus = (event: { preventDefault: () => void }) => {
    event.preventDefault();
  };

  const attachButton = !textOnly && (
    <button
      key="attach"
      type="button"
      className="stalker-icon-button"
      aria-label="Add attachment"
      onClick={() => fileInputRef.current?.click()}
      onPointerDown={keepTextareaFocus}
      onMouseDown={keepTextareaFocus}
      disabled={sendDisabled || busy || listening}
    >
      <Plus size={22} strokeWidth={2} aria-hidden="true" />
    </button>
  );

  const micButton = (
    <button
      key="mic"
      type="button"
      className="stalker-icon-button"
      aria-label="Start voice input"
      title="Browser dictation may send audio to a speech service"
      onClick={onVoiceStart ?? voice.start}
      onPointerDown={keepTextareaFocus}
      onMouseDown={keepTextareaFocus}
      disabled={busy}
    >
      <Mic size={20} aria-hidden="true" />
    </button>
  );

  const cancelVoiceButton = (
    <button
      type="button"
      className="stalker-icon-button stalker-cancel-button"
      aria-label="Cancel voice input"
      onClick={() => onVoiceCancel?.()}
      onPointerDown={keepTextareaFocus}
      onMouseDown={keepTextareaFocus}
    >
      <X size={20} aria-hidden="true" />
    </button>
  );

  const stopButton = onStop && (
    <button
      type="button"
      className="stalker-send-button stalker-stop-button"
      aria-label="Stop generating"
      onClick={() => onStop?.()}
      onPointerDown={keepTextareaFocus}
      onMouseDown={keepTextareaFocus}
    >
      <Square size={14} fill="currentColor" strokeWidth={0} aria-hidden="true" />
    </button>
  );

  const sendButton = (
    <button
      type="button"
      className="stalker-send-button"
      aria-label="Send message"
      onClick={e => { if (!e.detail || !voice.ignoreTap()) attemptSend(); }}
      onPointerDown={keepTextareaFocus}
      onMouseDown={keepTextareaFocus}
      disabled={!canSend}
    >
      <ArrowUp size={20} strokeWidth={2.4} aria-hidden="true" />
    </button>
  );

  return (
    <div
      className={`stalker-composer${className ? ` ${className}` : ""}`}
      data-expanded={expanded ? "true" : "false"}
      data-status={status}
      data-voice={!!voice.state}
      onKeyDown={e => {
        if (voice.state && e.key === "Escape") {
          e.stopPropagation();
          voice.cancel();
        }
      }}
      style={dockStyle}
    >
      <form
        className="stalker-surface"
        aria-label="Message composer"
        onSubmit={handleSubmit}
      >
        <input
          ref={fileInputRef}
          className="stalker-composer-file-input"
          type="file"
          multiple
          tabIndex={-1}
          aria-label="Attach files"
          onChange={handleFileChange}
        />

        {voice.error && (
          <div className="stalker-voice-error" role="alert">
            {voice.error}
            <button type="button" aria-label="Dismiss voice error" onClick={voice.dismiss}><X size={18}/></button>
          </div>
        )}
        <div className="stalker-compose-body">
          <div className="stalker-compose-content">
            {attachments.length > 0 && (
              <ul className="stalker-attachments" aria-label="Attachments">
                {attachments.map((attachment) => (
                  <li key={attachment.id} className="stalker-attachment-chip">
                    <span className="stalker-attachment-name" title={attachment.name}>
                      {attachment.name}
                    </span>
                    <button
                      type="button"
                      className="stalker-attachment-remove"
                      aria-label={`Remove attachment ${attachment.name}`}
                      onClick={() => onRemoveAttachment?.(attachment.id)}
                      onPointerDown={keepTextareaFocus}
                      onMouseDown={keepTextareaFocus}
                      disabled={busy || !!voice.state}
                    >
                      <X size={14} aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="stalker-row-main">
              <div
                className="stalker-main-side stalker-main-left"
                aria-hidden={expanded ? "true" : undefined}
                inert={expanded ? true : undefined}
              >
                {attachButton}
              </div>
              <textarea
                key="textarea"
                ref={textareaRef}
                className="stalker-textarea"
                aria-label="Message"
                aria-readonly={!!voice.state}
                tabIndex={voice.state ? -1 : undefined}
                onBeforeInput={e => { if (voice.state) e.preventDefault(); }}
                placeholder={placeholder}
                rows={1}
                value={value}
                onChange={handleChange}
                onFocus={handleFocus}
                onBlur={handleBlur}
                onKeyDown={handleKeyDown}
                onCompositionStart={() => {
                  composingRef.current = true;
                }}
                onCompositionEnd={() => {
                  composingRef.current = false;
                }}
                autoCapitalize="sentences"
                autoCorrect="on"
                spellCheck
                enterKeyHint="enter"
              />
              <div
                className="stalker-main-side stalker-main-right"
                aria-hidden={expanded ? "true" : undefined}
                inert={expanded ? true : undefined}
              >
                {micButton}
                {busy && !expanded && stopButton}
              </div>
            </div>

            <div
              className="stalker-actions"
              aria-hidden={expanded && !voice.state ? undefined : "true"}
              inert={expanded && !voice.state ? undefined : true}
            >
              <div className="stalker-actions-clip">
                <div className="stalker-row-actions">
                  <div className="stalker-actions-left">
                    {attachButton}
                    {listening ? (
                      <div
                        className="stalker-listening-pill"
                        role="status"
                        aria-live="polite"
                      >
                        <span
                          className="stalker-listening-dot"
                          aria-hidden="true"
                        />
                        Listening…
                      </div>
                    ) : (
                      models.length > 0 && (
                        <div
                          className="stalker-model-pill"
                          title={selectedModelTitle || undefined}
                        >
                          <span
                            className="stalker-model-label"
                            aria-hidden="true"
                            title={selectedModelTitle || undefined}
                          >
                            {selectedModelLabel}
                          </span>
                          <select
                            className="stalker-model-select"
                            aria-label="Provider and model"
                            title={selectedModelTitle || undefined}
                            value={selectedModel}
                            onChange={(event) =>
                              onModelSelect?.(event.target.value)
                            }
                            disabled={busy}
                          >
                            {models.map((model) => (
                              <option key={model.id} value={model.id}>
                                {formatModelOptionLabel(model)}
                              </option>
                            ))}
                          </select>
                        </div>
                      )
                    )}
                  </div>
                  <div className="stalker-actions-right">
                    {listening
                      ? cancelVoiceButton
                      : busy
                        ? stopButton
                        : (
                            <>
                              {micButton}
                              {(canSend || (sendDisabled && (hasText || attachments.length > 0))) && sendButton}
                            </>
                          )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
        {voice.state && <VoiceBar state={voice.state} cancel={voice.cancel} stop={voice.stop}/>}
        {status === "error" && !voice.state && (
          <div className="stalker-error" role="alert">
            <span className="stalker-error-text">
              {errorMessage || "Could not send message."}
            </span>
            <div className="stalker-error-actions">
              {onRetry && (
                <button
                  type="button"
                  className="stalker-text-button"
                  onClick={onRetry}
                  onPointerDown={keepTextareaFocus}
                  onMouseDown={keepTextareaFocus}
                >
                  Retry
                </button>
              )}
              {onRestoreDraft && (
                <button
                  type="button"
                  className="stalker-text-button"
                  onClick={onRestoreDraft}
                  onPointerDown={keepTextareaFocus}
                  onMouseDown={keepTextareaFocus}
                >
                  Restore draft
                </button>
              )}
            </div>
          </div>
        )}
      </form>
    </div>
  );
}
