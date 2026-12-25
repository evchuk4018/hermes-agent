import { useEffect, useRef, useState } from "react";
import { StalkerBottomNav } from "./StalkerBottomNav";
import { StalkerFixturePanel } from "./StalkerFixturePanel";
import { useStalkerKeyboardInset } from "./use-keyboard-inset";
import type { StalkerTab } from "./types";
import "./stalker-preview.css";

const TABS: StalkerTab[] = ["agent", "chat"];

function readTabFromLocation(): StalkerTab {
  if (typeof window === "undefined") return "agent";
  return window.location.hash.toLowerCase() === "#chat" ? "chat" : "agent";
}

export function StalkerComposerPreview() {
  const [activeTab, setActiveTab] = useState<StalkerTab>(() =>
    readTabFromLocation(),
  );
  const [focusedTab, setFocusedTab] = useState<StalkerTab | null>(null);
  const shellRef = useRef<HTMLDivElement | null>(null);
  const keyboardInset = useStalkerKeyboardInset();
  const navSuppressed = focusedTab !== null || keyboardInset > 0;

  useEffect(() => {
    const syncFromLocation = () => setActiveTab(readTabFromLocation());
    window.addEventListener("popstate", syncFromLocation);
    window.addEventListener("hashchange", syncFromLocation);
    return () => {
      window.removeEventListener("popstate", syncFromLocation);
      window.removeEventListener("hashchange", syncFromLocation);
    };
  }, []);

  useEffect(() => {
    setFocusedTab(null);
    const activeElement = document.activeElement;
    if (
      activeElement instanceof HTMLElement &&
      shellRef.current?.contains(activeElement)
    ) {
      const panel = activeElement.closest<HTMLElement>("[data-stalker-panel]");
      if (panel && panel.dataset.tab !== activeTab) activeElement.blur();
    }
  }, [activeTab]);

  const handleSelectTab = (tab: StalkerTab) => {
    if (tab === activeTab) return;
    setActiveTab(tab);
    const hash = `#${tab}`;
    if (window.location.hash !== hash) {
      window.history.pushState({ stalkerTab: tab }, "", hash);
    }
  };

  const handleFocusChange = (tab: StalkerTab, focused: boolean) => {
    setFocusedTab((current) => {
      if (focused) return tab;
      return current === tab ? null : current;
    });
  };

  return (
    <div
      ref={shellRef}
      className="stalker-preview"
      data-suppress-nav={navSuppressed ? "true" : "false"}
      data-active-tab={activeTab}
    >
      <div className="stalker-preview-panels">
        {TABS.map((tab) => (
          <StalkerFixturePanel
            key={tab}
            tab={tab}
            active={tab === activeTab}
            onFocusChange={handleFocusChange}
          />
        ))}
      </div>

      <StalkerBottomNav
        activeTab={activeTab}
        onSelect={handleSelectTab}
        suppressed={navSuppressed}
      />
    </div>
  );
}
