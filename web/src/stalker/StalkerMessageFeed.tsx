import { QuestionCard } from "./QuestionCard";
import { TaskReference } from "./StalkerActivity";
import { useEffect, useRef, useState } from "react";
import { Check, ChevronRight, Copy, Globe } from "lucide-react";
import { StalkerRichText } from "./StalkerRichText";
import type { StalkerAttachment, StalkerMessage } from "./types";
import "./stalker-message-feed.css";

export interface StalkerMessageFeedProps {
  messages: StalkerMessage[];
  threadId: string;
  label: string;
  onChoose?: (id: string, index: number) => void;
}

const PROGRESS_LABELS: Record<"searching" | "reading", string> = {
  searching: "Searching demo sources…",
  reading: "Reading demo notes…",
};

function safeSourceHref(url: string): string | null {
  const trimmed = url.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    return trimmed;
  } catch {
    return null;
  }
}

function formatBytes(sizeBytes?: number): string {
  if (typeof sizeBytes !== "number" || !Number.isFinite(sizeBytes)) return "";
  if (sizeBytes < 1024) return `${sizeBytes} B`;
  if (sizeBytes < 1024 * 1024) {
    return `${(sizeBytes / 1024).toFixed(sizeBytes < 10 * 1024 ? 1 : 0)} KB`;
  }
  return `${(sizeBytes / (1024 * 1024)).toFixed(1)} MB`;
}

function attachmentMeta(attachment: StalkerAttachment): string {
  return [formatBytes(attachment.sizeBytes), attachment.kind]
    .filter(Boolean)
    .join(" · ");
}

function MessageCopyButton({ content }: { content: string }) {
  const [copied, setCopied] = useState(false);
  const resetTimerRef = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
    },
    [],
  );

  const copyMessage = () => {
    const clipboard =
      typeof navigator !== "undefined" ? navigator.clipboard : undefined;
    if (!clipboard?.writeText) return;
    void clipboard
      .writeText(content)
      .then(() => {
        setCopied(true);
        if (resetTimerRef.current !== null) {
          window.clearTimeout(resetTimerRef.current);
        }
        resetTimerRef.current = window.setTimeout(() => {
          resetTimerRef.current = null;
          setCopied(false);
        }, 1200);
      })
      .catch(() => {});
  };

  return (
    <button
      type="button"
      className="stalker-message-copy stalker-soft-copy"
      data-copied={copied}
      aria-label="Copy reply"
      onClick={copyMessage}
    >
      <span className="stalker-copy-glyphs">
        <Copy size={15} strokeWidth={1.5} className="stalker-copy-glyph" aria-hidden="true" />
        <Check size={16} strokeWidth={1.8} className="stalker-check-glyph" aria-hidden="true" />
      </span>
    </button>
  );
}

export function StalkerMessageFeed({
  messages,
  threadId,
  label,
  onChoose,
}: StalkerMessageFeedProps) {
  return (
    <div
      className="stalker-message-feed"
      data-testid={`stalker-message-feed-${threadId}`}
      data-thread-id={threadId}
      role="log"
      aria-label={`${label} demo messages`}
    >
      {messages.map((message) => {
        const question = threadId === "fixture-agent" && onChoose ? message.question : undefined;
        const isUser = message.role === "user";
        const attachments = message.attachments ?? [];
        const sources = message.sources ?? [];
        const showFooter =
          !isUser &&
          (message.status === "completed" ||
            message.status === "stopped" ||
            message.status === "error");
        const showLoading =
          !isUser &&
          message.status === "generating" &&
          message.content.length === 0 &&
          !message.progress;
        const activeProgress =
          !isUser && message.progress && message.progress !== "ready"
            ? message.progress
            : null;

        return (
          <article
            key={message.id}
            className={`stalker-message stalker-message--${message.role}`}
            data-message-id={message.id}
            data-role={message.role}
            data-message-status={message.status}
            data-message-progress={message.progress}
          >
            {activeProgress && (
              <div
                className="stalker-message-progress"
                role="status"
                aria-live="polite"
                data-progress-stage={activeProgress}
              >
                <span
                  className="stalker-message-progress-dot"
                  aria-hidden="true"
                />
                {PROGRESS_LABELS[activeProgress]}
              </div>
            )}

            {!isUser && sources.length > 0 && (
              <details
                className="stalker-source-details"
                data-progress-stage={
                  message.progress === "ready" ? "ready" : undefined
                }
              >
                <summary>
                  <Globe
                    size={13}
                    strokeWidth={1.8}
                    className="stalker-source-pill-icon"
                    aria-hidden="true"
                  />
                  <span className="stalker-source-pill-label">
                    {sources.length} demo source
                    {sources.length === 1 ? "" : "s"}
                  </span>
                  <ChevronRight
                    size={14}
                    strokeWidth={1.8}
                    className="stalker-source-chevron"
                    aria-hidden="true"
                  />
                </summary>
                <div className="stalker-source-panel">
                  <div className="stalker-source-header">Demo sources</div>
                  <ol className="stalker-source-list">
                    {sources.map((source) => {
                      const href = safeSourceHref(source.url);
                      return (
                        <li key={source.id} className="stalker-source-item stalker-source-chip">
                          <span className="stalker-source-id">{source.id}</span>
                          <div className="stalker-source-item-body">
                            {href ? (
                              <a className="stalker-source-item-title" href={href} target="_blank" rel="noopener noreferrer">
                                {source.title}
                                <span className="stalker-source-url">{source.url}</span>
                              </a>
                            ) : (
                              <span className="stalker-source-item-title">{source.title}</span>
                            )}
                            <span className="stalker-source-description">{source.description}</span>
                          </div>
                        </li>
                      );
                    })}
                  </ol>
                </div>
              </details>
            )}

            {!(threadId === "fixture-agent" && message.taskId === "agenda") && (
              <div className="stalker-message-bubble">
                {isUser ? (
                  <span className="stalker-message-text">{message.content}</span>
                ) : (
                  <>
                    {showLoading && (
                      <span
                        className="stalker-message-loading"
                        role="status"
                        aria-label="Generating reply"
                      >
                        <span
                          className="stalker-message-loading-dot"
                          aria-hidden="true"
                        />
                        <span
                          className="stalker-message-loading-dot"
                          aria-hidden="true"
                        />
                        <span
                          className="stalker-message-loading-dot"
                          aria-hidden="true"
                        />
                      </span>
                    )}
                    <StalkerRichText
                      className="stalker-message-text stalker-richtext"
                      content={message.content}
                      flow={message.streamed === true}
                    />
                  </>
                )}
              </div>
            )}

            {question && onChoose && (
              <QuestionCard
                prompt={question.prompt}
                options={question.options}
                selected={question.selected}
                onChoose={index => {
                  onChoose(message.id, index);
                  return true;
                }}
              />
            )}
            {threadId === "fixture-agent" && message.taskId && <TaskReference id={message.taskId} />}
            {attachments.length > 0 && (
              <ul
                className="stalker-message-attachments"
                aria-label="Message attachments"
              >
                {attachments.map((attachment) => {
                  const meta = attachmentMeta(attachment);
                  return (
                    <li
                      key={attachment.id}
                      className="stalker-message-attachment"
                      title={attachment.name}
                    >
                      <span className="stalker-message-attachment-name">
                        {attachment.name}
                      </span>
                      {meta && (
                        <span className="stalker-message-attachment-meta">
                          {meta}
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}

            {showFooter && (
              <div className="stalker-message-footer">
                {message.status === "stopped" && (
                  <span className="stalker-message-state">Stopped</span>
                )}
                {message.status === "error" && (
                  <span className="stalker-message-state">Error</span>
                )}
                {message.status === "completed" && (
                  <MessageCopyButton content={message.content} />
                )}
              </div>
            )}
          </article>
        );
      })}
    </div>
  );
}
