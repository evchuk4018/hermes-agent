import type { KeyboardEvent } from "react";
import type { StalkerTab } from "./types";
import "./stalker-bottom-nav.css";

const TABS: { id: StalkerTab; label: string }[] = [
  { id: "agent", label: "Agent" },
  { id: "chat", label: "Chat" },
];

function AgentIcon({ active }: { active: boolean }) {
  return (
    <svg
      className="stalker-bottom-nav-icon"
      viewBox="0 0 24 24"
      width="24"
      height="24"
      aria-hidden="true"
      focusable="false"
    >
      <path
        d="M16.185 4.751 A4.5 4.5 0 0 1 20.37 12 A4.5 4.5 0 0 1 16.185 19.249 A4.5 4.5 0 0 1 7.815 19.249 A4.5 4.5 0 0 1 3.63 12 A4.5 4.5 0 0 1 7.815 4.751 A4.5 4.5 0 0 1 16.185 4.751 Z M12 9.8 A2.2 2.2 0 1 0 12 14.2 A2.2 2.2 0 1 0 12 9.8 Z"
        fill={active ? "currentColor" : "none"}
        fillRule="evenodd"
        stroke="currentColor"
        strokeWidth={active ? 0 : 1.8}
        strokeLinejoin="round"
      />
    </svg>
  );
}

function ChatIcon({ active }: { active: boolean }) {
  return (
    <svg
      className="stalker-bottom-nav-icon"
      viewBox="0 0 24 24"
      width="24"
      height="24"
      aria-hidden="true"
      focusable="false"
    >
      <path
        d="M12 3.6c-4.9 0-8.8 3.5-8.8 7.8 0 1.8.67 3.48 1.8 4.8L4 20.4l4.55-1.99c1.04.37 2.2.58 3.45.58 4.9 0 8.8-3.5 8.8-7.8S16.9 3.6 12 3.6Z"
        fill={active ? "currentColor" : "none"}
        stroke="currentColor"
        strokeWidth={active ? 0 : 1.8}
        strokeLinejoin="round"
      />
    </svg>
  );
}

export interface StalkerBottomNavProps {
  activeTab: StalkerTab;
  onSelect: (tab: StalkerTab) => void;
  suppressed?: boolean;
}

export function StalkerBottomNav({
  activeTab,
  onSelect,
  suppressed = false,
}: StalkerBottomNavProps) {
  const activeIndex = activeTab === "chat" ? 1 : 0;

  const handleKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    currentIndex: number,
  ) => {
    let nextIndex: number;
    switch (event.key) {
      case "ArrowLeft":
        nextIndex = (currentIndex - 1 + TABS.length) % TABS.length;
        break;
      case "ArrowRight":
        nextIndex = (currentIndex + 1) % TABS.length;
        break;
      case "Home":
        nextIndex = 0;
        break;
      case "End":
        nextIndex = TABS.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    const nextTab = TABS[nextIndex].id;
    onSelect(nextTab);
    document.getElementById(`stalker-tab-${nextTab}`)?.focus();
  };

  return (
    <div
      className="stalker-bottom-nav-shell"
      data-suppressed={suppressed ? "true" : "false"}
      aria-hidden={suppressed ? "true" : undefined}
      inert={suppressed ? true : undefined}
    >
      <nav className="stalker-bottom-nav" aria-label="Primary">
        <div className="stalker-bottom-nav-track" aria-hidden="true">
          <span
            className="stalker-bottom-nav-thumb"
            style={{ transform: `translateX(${activeIndex * 100}%)` }}
          >
            <span className="stalker-bottom-nav-pill" />
          </span>
        </div>
        <div
          className="stalker-bottom-nav-tabs"
          role="tablist"
          aria-label="Primary destinations"
        >
          {TABS.map((tab, index) => {
            const active = tab.id === activeTab;
            return (
              <button
                key={tab.id}
                id={`stalker-tab-${tab.id}`}
                type="button"
                role="tab"
                className="stalker-bottom-nav-tab"
                aria-label={tab.label}
                aria-selected={active}
                aria-controls={`stalker-panel-${tab.id}`}
                tabIndex={active ? 0 : -1}
                data-active={active ? "true" : "false"}
                onClick={() => onSelect(tab.id)}
                onKeyDown={(event) => handleKeyDown(event, index)}
              >
                {tab.id === "agent" ? (
                  <AgentIcon active={active} />
                ) : (
                  <ChatIcon active={active} />
                )}
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
