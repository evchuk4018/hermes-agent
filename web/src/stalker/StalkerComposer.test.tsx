// @vitest-environment jsdom

import { act, useState, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StalkerComposer } from "./StalkerComposer";
import { StalkerComposerPreview } from "./StalkerComposerPreview";
import type {
  StalkerComposerProps,
  StalkerModelOption,
} from "./types";

const MODELS: StalkerModelOption[] = [
  { id: "fixture-flash", provider: "Fixture", label: "Demo Flash" },
  { id: "fixture-think", provider: "Fixture", label: "Demo Think" },
];

let container: HTMLDivElement;
let root: Root;

function ControlledComposer({
  initialValue = "",
  onValueChange,
  ...rest
}: Omit<Partial<StalkerComposerProps>, "value" | "onValueChange"> & {
  initialValue?: string;
  onValueChange?: (value: string) => void;
}) {
  const [value, setValue] = useState(initialValue);
  return (
    <StalkerComposer
      {...rest}
      value={value}
      onValueChange={(next) => {
        setValue(next);
        onValueChange?.(next);
      }}
    />
  );
}

async function render(ui: ReactNode) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(ui));
}

async function rerender(ui: ReactNode) {
  await act(async () => root.render(ui));
}

afterEach(async () => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  await act(async () => root?.unmount());
  container?.remove();
  localStorage.removeItem("stalker-agent-v1");
  localStorage.removeItem("stalker-activity-v1");
  window.history.replaceState(
    null,
    "",
    window.location.pathname + window.location.search,
  );
});

function isHiddenControl(el: Element): boolean {
  return el.closest('[inert], [aria-hidden="true"]') !== null;
}

function composer(): HTMLElement {
  const el = Array.from(
    container.querySelectorAll<HTMLElement>(".stalker-composer"),
  ).find((candidate) => !isHiddenControl(candidate));
  if (!el) throw new Error("composer not found");
  return el;
}

function textarea(): HTMLTextAreaElement {
  const el = Array.from(
    container.querySelectorAll<HTMLTextAreaElement>(
      'textarea[aria-label="Message"]',
    ),
  ).find((candidate) => !isHiddenControl(candidate));
  if (!el) throw new Error("textarea not found");
  return el;
}

function panel(tab: "agent" | "chat"): HTMLElement {
  const el = container.querySelector<HTMLElement>(
    `[data-stalker-panel="true"][data-tab="${tab}"]`,
  );
  if (!el) throw new Error(`panel not found: ${tab}`);
  return el;
}

function button(label: string): HTMLButtonElement {
  const el = Array.from(
    container.querySelectorAll<HTMLButtonElement>(
      `button[aria-label="${label}"]`,
    ),
  ).find((candidate) => !isHiddenControl(candidate));
  if (!el) throw new Error(`button not found: ${label}`);
  return el;
}

function maybeButton(label: string): HTMLButtonElement | null {
  return (
    Array.from(
      container.querySelectorAll<HTMLButtonElement>(
        `button[aria-label="${label}"]`,
      ),
    ).find((candidate) => !isHiddenControl(candidate)) ?? null
  );
}

async function click(element: HTMLElement) {
  await act(async () => element.click());
}

async function pointerDown(element: HTMLElement) {
  const event = new MouseEvent("pointerdown", {
    bubbles: true,
    cancelable: true,
  });
  await act(async () => element.dispatchEvent(event));
  return event;
}

async function typeInto(element: HTMLTextAreaElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLTextAreaElement.prototype,
    "value",
  )?.set;
  await act(async () => {
    setter?.call(element, value);
    element.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function pressKey(
  element: HTMLElement,
  init: KeyboardEventInit,
) {
  await act(async () => {
    element.dispatchEvent(
      new KeyboardEvent("keydown", {
        bubbles: true,
        cancelable: true,
        ...init,
      }),
    );
  });
}

async function dispatchComposition(element: HTMLElement, type: string) {
  await act(async () => {
    element.dispatchEvent(new Event(type, { bubbles: true }));
  });
}

describe("StalkerComposer", () => {
  it("renders the idle capsule with accessible native controls", async () => {
    await render(<ControlledComposer />);

    expect(composer().dataset.expanded).toBe("false");
    expect(
      container.querySelector('form[aria-label="Message composer"]'),
    ).not.toBeNull();
    expect(textarea().placeholder).toBe("Send a message");
    expect(textarea().rows).toBe(1);
    expect(button("Add attachment")).not.toBeNull();
    expect(button("Start voice input")).not.toBeNull();
    expect(maybeButton("Send message")).toBeNull();
    expect(maybeButton("Stop generating")).toBeNull();

    const fileInput = container.querySelector<HTMLInputElement>(
      'input[type="file"]',
    );
    expect(fileInput).not.toBeNull();
    expect(fileInput?.getAttribute("aria-label")).toBe("Attach files");
  });

  it("expands on focus, reports focus/blur, and keeps the draft on blur", async () => {
    const onFocus = vi.fn();
    const onBlur = vi.fn();
    await render(<ControlledComposer onFocus={onFocus} onBlur={onBlur} />);

    expect(composer().dataset.expanded).toBe("false");
    await act(async () => textarea().focus());
    expect(onFocus).toHaveBeenCalledTimes(1);
    expect(composer().dataset.expanded).toBe("true");

    await typeInto(textarea(), "keep me");
    await act(async () => textarea().blur());
    expect(onBlur).toHaveBeenCalledTimes(1);
    expect(textarea().value).toBe("keep me");
    expect(composer().dataset.expanded).toBe("true");
    expect(button("Send message")).not.toBeNull();
  });

  it("disables empty sends and reports draft edits", async () => {
    const onSend = vi.fn();
    const onValueChange = vi.fn();
    await render(
      <ControlledComposer
        initialValue="   "
        enterToSend
        onSend={onSend}
        onValueChange={onValueChange}
      />,
    );

    expect(maybeButton("Send message")).toBeNull();
    await pressKey(textarea(), { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();

    await typeInto(textarea(), "Hello");
    expect(onValueChange).toHaveBeenLastCalledWith("Hello");
    expect(button("Send message")).not.toBeNull();
  });

  it("sends the draft, attachments, and selected model from the explicit control", async () => {
    const onSend = vi.fn();
    await render(
      <ControlledComposer
        initialValue="Hello there"
        models={MODELS}
        selectedModelId="fixture-think"
        attachments={[{ id: "a1", name: "notes.txt" }]}
        onSend={onSend}
      />,
    );

    await click(button("Send message"));
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onSend).toHaveBeenCalledWith({
      text: "Hello there",
      attachments: [{ id: "a1", name: "notes.txt" }],
      modelId: "fixture-think",
    });
  });

  it("preserves multiline drafts and sends them intact", async () => {
    const onSend = vi.fn();
    await render(
      <ControlledComposer
        initialValue={"Line one\nLine two"}
        onSend={onSend}
      />,
    );

    expect(textarea().value).toBe("Line one\nLine two");
    await click(button("Send message"));
    expect(onSend).toHaveBeenCalledWith(
      expect.objectContaining({ text: "Line one\nLine two" }),
    );
  });

  it("sends on desktop Enter, ignores Shift+Enter, and requires explicit send on mobile", async () => {
    const onSend = vi.fn();
    await render(
      <ControlledComposer initialValue="Desktop draft" enterToSend onSend={onSend} />,
    );

    await pressKey(textarea(), { key: "Enter", shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();

    await pressKey(textarea(), { key: "Enter" });
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onSend).toHaveBeenCalledWith(
      expect.objectContaining({ text: "Desktop draft" }),
    );
  });

  it("does not send on Enter when mobile explicit-send mode is active", async () => {
    const onSend = vi.fn();
    await render(
      <ControlledComposer
        initialValue="Mobile draft"
        enterToSend={false}
        onSend={onSend}
      />,
    );

    await pressKey(textarea(), { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();

    await click(button("Send message"));
    expect(onSend).toHaveBeenCalledTimes(1);
  });

  it("is IME-safe while composing and sends after composition ends", async () => {
    const onSend = vi.fn();
    await render(
      <ControlledComposer initialValue="こんにちは" enterToSend onSend={onSend} />,
    );

    await dispatchComposition(textarea(), "compositionstart");
    await pressKey(textarea(), { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();

    await dispatchComposition(textarea(), "compositionend");
    await pressKey(textarea(), { key: "Enter", isComposing: true });
    expect(onSend).not.toHaveBeenCalled();

    await pressKey(textarea(), { key: "Enter" });
    expect(onSend).toHaveBeenCalledTimes(1);
  });

  it("preserves textarea focus through pointerdown on send until the action runs", async () => {
    const onSend = vi.fn();
    const onBlur = vi.fn();
    await render(
      <ControlledComposer
        initialValue="Touch draft"
        onSend={onSend}
        onBlur={onBlur}
      />,
    );

    await act(async () => textarea().focus());
    expect(document.activeElement).toBe(textarea());

    const down = await pointerDown(button("Send message"));
    expect(down.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(textarea());
    expect(onBlur).not.toHaveBeenCalled();
    expect(onSend).not.toHaveBeenCalled();

    await click(button("Send message"));
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onSend).toHaveBeenCalledWith(
      expect.objectContaining({ text: "Touch draft" }),
    );
  });

  it("dismisses the keyboard by blurring the textarea on send", async () => {
    const onSend = vi.fn();
    const onBlur = vi.fn();
    await render(
      <ControlledComposer initialValue="Send me" onSend={onSend} onBlur={onBlur} />,
    );

    await act(async () => textarea().focus());
    expect(document.activeElement).toBe(textarea());

    await click(button("Send message"));
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onBlur).toHaveBeenCalledTimes(1);
    expect(document.activeElement).not.toBe(textarea());
  });

  it("shows a stop control while generating and blocks duplicate submits", async () => {
    const onSend = vi.fn();
    const onStop = vi.fn();
    await render(
      <ControlledComposer
        initialValue="Generating"
        status="generating"
        enterToSend
        onSend={onSend}
        onStop={onStop}
      />,
    );

    expect(maybeButton("Send message")).toBeNull();
    expect(button("Stop generating")).not.toBeNull();
    await pressKey(textarea(), { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();

    await click(button("Stop generating"));
    expect(onStop).toHaveBeenCalledTimes(1);
  });

  it("collapses an empty generating composer to the resting capsule with Stop", async () => {
    const onStop = vi.fn();
    await render(<ControlledComposer status="generating" onStop={onStop} />);

    expect(composer().dataset.expanded).toBe("false");
    expect(maybeButton("Send message")).toBeNull();
    expect(button("Stop generating")).not.toBeNull();
    expect(button("Start voice input").disabled).toBe(true);
    expect(button("Add attachment").disabled).toBe(true);

    await click(button("Stop generating"));
    expect(onStop).toHaveBeenCalledTimes(1);

    await act(async () => textarea().focus());
    expect(composer().dataset.expanded).toBe("true");
    expect(button("Stop generating")).not.toBeNull();

    await act(async () => textarea().blur());
    expect(composer().dataset.expanded).toBe("false");
    expect(button("Stop generating")).not.toBeNull();
  });

  it("renders an error alert with retry and draft restore callbacks", async () => {
    const onRetry = vi.fn();
    const onRestoreDraft = vi.fn();
    await render(
      <ControlledComposer
        status="error"
        errorMessage="Demo failure"
        onRetry={onRetry}
        onRestoreDraft={onRestoreDraft}
      />,
    );

    const alert = container.querySelector<HTMLElement>(
      '.stalker-error[role="alert"]',
    );
    expect(alert?.textContent).toContain("Demo failure");
    expect(composer().dataset.expanded).toBe("true");

    const retry = Array.from(container.querySelectorAll("button")).find(
      (el) => el.textContent === "Retry",
    );
    const restore = Array.from(container.querySelectorAll("button")).find(
      (el) => el.textContent === "Restore draft",
    );
    expect(retry).not.toBeUndefined();
    expect(restore).not.toBeUndefined();

    await click(retry as HTMLButtonElement);
    await click(restore as HTMLButtonElement);
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(onRestoreDraft).toHaveBeenCalledTimes(1);
  });

  it("uses a native file picker callback and removes fixture attachments", async () => {
    const onAttach = vi.fn();
    const onRemoveAttachment = vi.fn();
    await render(
      <ControlledComposer
        onAttach={onAttach}
        onRemoveAttachment={onRemoveAttachment}
      />,
    );

    const fileInput = container.querySelector<HTMLInputElement>(
      'input[type="file"]',
    );
    if (!fileInput) throw new Error("file input not found");
    const file = new File(["demo"], "notes.txt", { type: "text/plain" });
    Object.defineProperty(fileInput, "files", {
      configurable: true,
      value: [file],
    });
    await act(async () => {
      fileInput.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(onAttach).toHaveBeenCalledTimes(1);
    const attachedFiles = onAttach.mock.calls[0]?.[0] as File[];
    expect(attachedFiles[0]?.name).toBe("notes.txt");

    await rerender(
      <ControlledComposer
        attachments={[{ id: "a1", name: "notes.txt" }]}
        onAttach={onAttach}
        onRemoveAttachment={onRemoveAttachment}
      />,
    );
    expect(composer().dataset.expanded).toBe("true");
    await click(button("Remove attachment notes.txt"));
    expect(onRemoveAttachment).toHaveBeenCalledWith("a1");
  });

  it("selects fixture models through the accessible native select", async () => {
    const onModelSelect = vi.fn();
    await render(
      <ControlledComposer
        initialValue="Pick a model"
        models={MODELS}
        selectedModelId="fixture-flash"
        onModelSelect={onModelSelect}
      />,
    );

    const select = container.querySelector<HTMLSelectElement>(
      'select[aria-label="Provider and model"]',
    );
    expect(select).not.toBeNull();
    expect(Array.from(select?.options ?? []).map((o) => o.textContent)).toEqual([
      "Fixture · Demo Flash",
      "Fixture · Demo Think",
    ]);
    expect(
      container.querySelector(".stalker-model-label")?.textContent,
    ).toBe("Demo Flash");
    const pill = container.querySelector(".stalker-model-pill");
    expect(pill?.getAttribute("title")).toBe("Fixture · Demo Flash");
    expect(select?.getAttribute("title")).toBe("Fixture · Demo Flash");

    if (!select) return;
    await act(async () => {
      select.value = "fixture-think";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(onModelSelect).toHaveBeenCalledWith("fixture-think");
  });

  it("supports mocked listening state and cancel control", async () => {
    const onVoiceStart = vi.fn();
    const onVoiceCancel = vi.fn();
    await render(
      <ControlledComposer
        onVoiceStart={onVoiceStart}
        onVoiceCancel={onVoiceCancel}
      />,
    );

    await click(button("Start voice input"));
    expect(onVoiceStart).toHaveBeenCalledTimes(1);

    await rerender(
      <ControlledComposer
        voiceState="listening"
        onVoiceStart={onVoiceStart}
        onVoiceCancel={onVoiceCancel}
      />,
    );
    expect(composer().dataset.expanded).toBe("true");
    expect(container.textContent).toContain("Listening…");
    await click(button("Cancel voice input"));
    expect(onVoiceCancel).toHaveBeenCalledTimes(1);
  });
});

describe("StalkerComposerPreview", () => {
  function preview(): HTMLElement {
    const el = container.querySelector<HTMLElement>(".stalker-preview");
    if (!el) throw new Error("preview not found");
    return el;
  }

  function navShell(): HTMLElement {
    const el = container.querySelector<HTMLElement>(
      ".stalker-bottom-nav-shell",
    );
    if (!el) throw new Error("bottom nav not found");
    return el;
  }

  it("keeps nav suppressed through send pointerdown and restores it after send", async () => {
    await render(<StalkerComposerPreview />);

    expect(preview().dataset.suppressNav).toBe("false");
    expect(navShell().dataset.suppressed).toBe("false");

    await act(async () => textarea().focus());
    await typeInto(textarea(), "Touch send");
    expect(preview().dataset.suppressNav).toBe("true");
    expect(navShell().dataset.suppressed).toBe("true");
    expect(navShell().getAttribute("aria-hidden")).toBe("true");
    expect(navShell().hasAttribute("inert")).toBe(true);

    const down = await pointerDown(button("Send message"));
    expect(down.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(textarea());
    expect(preview().dataset.suppressNav).toBe("true");

    await click(button("Send message"));
    expect(document.activeElement).not.toBe(textarea());
    expect(preview().dataset.suppressNav).toBe("false");
    expect(navShell().dataset.suppressed).toBe("false");
    expect(navShell().getAttribute("aria-hidden")).toBeNull();
    expect(navShell().hasAttribute("inert")).toBe(false);
    expect(container.textContent).toContain("generating");
  });

  it("restores the bottom nav after mock send while generating", async () => {
    await render(<StalkerComposerPreview />);

    expect(preview().dataset.suppressNav).toBe("false");
    expect(navShell().dataset.suppressed).toBe("false");
    expect(
      container.querySelector('[data-testid="reserved-nav-space"]'),
    ).toBeNull();

    await act(async () => textarea().focus());
    expect(preview().dataset.suppressNav).toBe("true");

    await typeInto(textarea(), "Generate without nav suppression");
    await click(button("Send message"));

    expect(document.activeElement).not.toBe(textarea());
    expect(preview().dataset.suppressNav).toBe("false");
    expect(navShell().dataset.suppressed).toBe("false");
    expect(container.textContent).toContain("generating");
    expect(composer().dataset.expanded).toBe("false");
    expect(button("Stop generating")).not.toBeNull();
  });
});

describe("Stalker mobile fixture shell", () => {
  function preview(): HTMLElement {
    const el = container.querySelector<HTMLElement>(".stalker-preview");
    if (!el) throw new Error("preview not found");
    return el;
  }

  function navShell(): HTMLElement {
    const el = container.querySelector<HTMLElement>(
      ".stalker-bottom-nav-shell",
    );
    if (!el) throw new Error("bottom nav not found");
    return el;
  }

  it("renders exactly two icon-only tabs with Agent selected by default", async () => {
    await render(<StalkerComposerPreview />);

    const tabs = Array.from(
      container.querySelectorAll<HTMLButtonElement>('[role="tab"]'),
    );
    expect(tabs).toHaveLength(2);
    expect(tabs.map((tab) => tab.getAttribute("aria-label"))).toEqual([
      "Agent",
      "Chat",
    ]);
    expect(tabs.every((tab) => tab.textContent === "")).toBe(true);

    expect(button("Agent").getAttribute("aria-selected")).toBe("true");
    expect(button("Chat").getAttribute("aria-selected")).toBe("false");
    expect(panel("agent").dataset.active).toBe("true");
    expect(panel("chat").dataset.active).toBe("false");
    expect(panel("chat").getAttribute("aria-hidden")).toBe("true");
    expect(panel("chat").hasAttribute("inert")).toBe(true);
    expect(navShell().dataset.suppressed).toBe("false");
  });

  it("restores Chat from a #chat deep link", async () => {
    window.history.replaceState(null, "", "#chat");
    await render(<StalkerComposerPreview />);

    expect(button("Chat").getAttribute("aria-selected")).toBe("true");
    expect(button("Agent").getAttribute("aria-selected")).toBe("false");
    expect(panel("chat").dataset.active).toBe("true");
    expect(panel("agent").dataset.active).toBe("false");
    expect(panel("agent").getAttribute("aria-hidden")).toBe("true");
  });

  it("restores Agent from an explicit #agent deep link", async () => {
    window.history.replaceState(null, "", "#agent");
    await render(<StalkerComposerPreview />);

    expect(button("Agent").getAttribute("aria-selected")).toBe("true");
    expect(panel("agent").dataset.active).toBe("true");
    expect(panel("chat").dataset.active).toBe("false");
  });

  it("pushes history on tab changes and restores tabs from popstate and hash changes", async () => {
    const pushSpy = vi.spyOn(window.history, "pushState");
    await render(<StalkerComposerPreview />);

    await click(button("Chat"));
    expect(pushSpy).toHaveBeenCalledTimes(1);
    expect(pushSpy).toHaveBeenLastCalledWith(
      { stalkerTab: "chat" },
      "",
      "#chat",
    );
    expect(button("Chat").getAttribute("aria-selected")).toBe("true");
    expect(panel("chat").dataset.active).toBe("true");

    await click(button("Chat"));
    expect(pushSpy).toHaveBeenCalledTimes(1);

    await click(button("Agent"));
    expect(pushSpy).toHaveBeenCalledTimes(2);
    expect(pushSpy).toHaveBeenLastCalledWith(
      { stalkerTab: "agent" },
      "",
      "#agent",
    );
    expect(panel("agent").dataset.active).toBe("true");

    window.history.replaceState(null, "", "#chat");
    await act(async () => {
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(panel("chat").dataset.active).toBe("true");
    expect(button("Chat").getAttribute("aria-selected")).toBe("true");

    window.history.replaceState(null, "", "#agent");
    await act(async () => {
      window.dispatchEvent(new Event("hashchange"));
    });
    expect(panel("agent").dataset.active).toBe("true");
    expect(button("Agent").getAttribute("aria-selected")).toBe("true");
  });

  it("preserves independent drafts, models, and scroll across tab switches", async () => {
    await render(<StalkerComposerPreview />);

    await act(async () => textarea().focus());
    await typeInto(textarea(), "Agent draft");
    const agentSelect = panel("agent").querySelector<HTMLSelectElement>(
      'select[aria-label="Provider and model"]',
    );
    if (!agentSelect) throw new Error("agent model select not found");
    await act(async () => {
      agentSelect.value = "fixture-think";
      agentSelect.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const agentScroll = panel("agent").querySelector<HTMLElement>(
      '[data-testid="stalker-scroll-agent"]',
    );
    if (!agentScroll) throw new Error("agent scroll not found");
    agentScroll.scrollTop = 180;
    await act(async () => textarea().blur());

    await click(button("Chat"));
    expect(panel("chat").dataset.active).toBe("true");
    expect(textarea().value).toBe("");
    await act(async () => textarea().focus());
    await typeInto(textarea(), "Chat draft");
    await act(async () => textarea().blur());

    await click(button("Agent"));
    expect(textarea().value).toBe("Agent draft");
    expect(
      panel("agent").querySelector<HTMLSelectElement>(
        'select[aria-label="Provider and model"]',
      )?.value,
    ).toBe("fixture-think");
    expect(agentScroll.scrollTop).toBe(180);

    await click(button("Chat"));
    expect(textarea().value).toBe("Chat draft");
    expect(
      panel("chat").querySelector<HTMLSelectElement>(
        'select[aria-label="Provider and model"]',
      )?.value,
    ).toBe("fixture-flash");
  });

  it("keeps per-tab generation running and preserves the other tab draft while hidden", async () => {
    vi.useFakeTimers();
    try {
      await render(<StalkerComposerPreview />);

      await act(async () => textarea().focus());
      await typeInto(textarea(), "Agent run");
      await click(button("Send message"));
      expect(panel("agent").dataset.status).toBe("generating");
      expect(panel("chat").dataset.status).toBe("idle");
      expect(preview().dataset.suppressNav).toBe("false");
      expect(navShell().dataset.suppressed).toBe("false");

      await click(button("Chat"));
      expect(panel("chat").dataset.active).toBe("true");
      expect(panel("agent").dataset.status).toBe("generating");

      await act(async () => textarea().focus());
      await typeInto(textarea(), "Chat draft");
      await act(async () => textarea().blur());

      await act(async () => {
        vi.advanceTimersByTime(1000);
      });
      expect(panel("agent").dataset.status).toBe("idle");

      await click(button("Agent"));
      expect(panel("agent").dataset.status).toBe("idle");
      expect(panel("agent").textContent).toContain("Mock reply completed");
      expect(textarea().value).toBe("");

      await click(button("Chat"));
      expect(textarea().value).toBe("Chat draft");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("Stalker message feed fixture", () => {
  function panelMessages(tab: "agent" | "chat"): HTMLElement[] {
    return Array.from(
      panel(tab).querySelectorAll<HTMLElement>(".stalker-message"),
    );
  }

  function lastAssistant(tab: "agent" | "chat"): HTMLElement {
    const messages = Array.from(
      panel(tab).querySelectorAll<HTMLElement>(
        '.stalker-message[data-role="assistant"]',
      ),
    );
    const last = messages[messages.length - 1];
    if (!last) throw new Error(`assistant message not found: ${tab}`);
    return last;
  }

  function messageText(message: HTMLElement): string {
    return message.querySelector(".stalker-message-text")?.textContent ?? "";
  }

  function actionButton(
    label: string,
    tab: "agent" | "chat",
  ): HTMLButtonElement {
    const found = Array.from(
      panel(tab).querySelectorAll<HTMLButtonElement>("button"),
    ).find((el) => el.textContent === label);
    if (!found) throw new Error(`action button not found: ${label}`);
    return found;
  }

  async function setFailNext(tab: "agent" | "chat", checked: boolean) {
    const checkbox = panel(tab).querySelector<HTMLInputElement>(
      'input[type="checkbox"]',
    );
    if (!checkbox) throw new Error("fail-next checkbox not found");
    if (checkbox.checked !== checked) {
      await act(async () => checkbox.click());
    }
  }

  async function advance(ms: number) {
    await act(async () => {
      vi.advanceTimersByTime(ms);
    });
  }

  it("appends one user message and one assistant message per send and streams to completion", async () => {
    vi.useFakeTimers();
    try {
      await render(<StalkerComposerPreview />);
      const initial = panelMessages("agent");
      expect(initial.length).toBeGreaterThanOrEqual(4);
      expect(initial.length).toBeLessThanOrEqual(6);
      const initialUsers = initial.filter(
        (el) => el.dataset.role === "user",
      ).length;
      const initialAssistants = initial.filter(
        (el) => el.dataset.role === "assistant",
      ).length;

      await act(async () => textarea().focus());
      await typeInto(textarea(), "One turn please");
      await click(button("Send message"));

      const sent = panelMessages("agent");
      expect(sent).toHaveLength(initial.length + 2);
      expect(sent.filter((el) => el.dataset.role === "user")).toHaveLength(
        initialUsers + 1,
      );
      expect(sent.filter((el) => el.dataset.role === "assistant")).toHaveLength(
        initialAssistants + 1,
      );
      const userMessage = sent[sent.length - 2];
      expect(userMessage.dataset.messageId).toMatch(
        /^fixture-agent-msg-\d+$/,
      );
      expect(messageText(userMessage)).toBe("One turn please");
      const assistantId = lastAssistant("agent").dataset.messageId;
      expect(assistantId).toBeTruthy();

      await advance(1000);
      const completed = lastAssistant("agent");
      expect(completed.dataset.messageId).toBe(assistantId);
      expect(completed.dataset.messageStatus).toBe("completed");
      expect(messageText(completed).length).toBeGreaterThan(0);
      expect(panelMessages("agent")).toHaveLength(initial.length + 2);
      expect(panel("agent").dataset.status).toBe("idle");
    } finally {
      vi.useRealTimers();
    }
  });

  it("streams assistant text in local chunks before completing", async () => {
    vi.useFakeTimers();
    try {
      await render(<StalkerComposerPreview />);
      await act(async () => textarea().focus());
      await typeInto(textarea(), "Stream it");
      await click(button("Send message"));

      await advance(200);
      const partial = lastAssistant("agent");
      expect(partial.dataset.messageStatus).toBe("generating");
      expect(panel("agent").dataset.status).toBe("generating");
      const partialText = messageText(partial);
      expect(partialText.length).toBeGreaterThan(0);

      await advance(800);
      const completed = lastAssistant("agent");
      expect(completed.dataset.messageId).toBe(partial.dataset.messageId);
      expect(completed.dataset.messageStatus).toBe("completed");
      expect(messageText(completed).length).toBeGreaterThan(partialText.length);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps partial content when stopping a reply", async () => {
    vi.useFakeTimers();
    try {
      await render(<StalkerComposerPreview />);
      await act(async () => textarea().focus());
      await typeInto(textarea(), "Stop midway");
      await click(button("Send message"));
      await advance(250);

      const partialText = messageText(lastAssistant("agent"));
      expect(partialText.length).toBeGreaterThan(0);
      const countBeforeStop = panelMessages("agent").length;

      await click(button("Stop generating"));
      const stopped = lastAssistant("agent");
      expect(stopped.dataset.messageStatus).toBe("stopped");
      expect(messageText(stopped)).toBe(partialText);
      expect(panel("agent").dataset.status).toBe("idle");

      await advance(1000);
      expect(lastAssistant("agent").dataset.messageStatus).toBe("stopped");
      expect(messageText(lastAssistant("agent"))).toBe(partialText);
      expect(panelMessages("agent")).toHaveLength(countBeforeStop);
    } finally {
      vi.useRealTimers();
    }
  });

  it("retries the same assistant message without duplicating the user message", async () => {
    vi.useFakeTimers();
    try {
      await render(<StalkerComposerPreview />);
      await act(async () => textarea().focus());
      await typeInto(textarea(), "Please retry");
      await setFailNext("agent", true);
      await click(button("Send message"));
      await advance(700);

      expect(panel("agent").dataset.status).toBe("error");
      const failed = panelMessages("agent");
      const userId = failed[failed.length - 2].dataset.messageId;
      const assistantId = lastAssistant("agent").dataset.messageId;
      expect(lastAssistant("agent").dataset.messageStatus).toBe("error");
      const userCount = failed.filter((el) => el.dataset.role === "user").length;

      await click(actionButton("Retry", "agent"));
      expect(panel("agent").dataset.status).toBe("generating");
      expect(panelMessages("agent")).toHaveLength(failed.length);
      expect(lastAssistant("agent").dataset.messageId).toBe(assistantId);
      expect(messageText(lastAssistant("agent"))).toBe("");
      expect(panelMessages("agent")[failed.length - 2].dataset.messageId).toBe(
        userId,
      );
      expect(
        panelMessages("agent").filter((el) => el.dataset.role === "user"),
      ).toHaveLength(userCount);

      await advance(1000);
      const completed = lastAssistant("agent");
      expect(completed.dataset.messageId).toBe(assistantId);
      expect(completed.dataset.messageStatus).toBe("completed");
      expect(panel("agent").dataset.status).toBe("idle");
      expect(
        panelMessages("agent").filter((el) => el.dataset.role === "user"),
      ).toHaveLength(userCount);
    } finally {
      vi.useRealTimers();
    }
  });

  it("restores the failed draft and removes only that failed turn", async () => {
    vi.useFakeTimers();
    try {
      await render(<StalkerComposerPreview />);
      await act(async () => textarea().focus());
      await typeInto(textarea(), "Restore this");

      const fileInput = panel("agent").querySelector<HTMLInputElement>(
        'input[type="file"]',
      );
      if (!fileInput) throw new Error("file input not found");
      const file = new File(["demo"], "notes.txt", { type: "text/plain" });
      Object.defineProperty(fileInput, "files", {
        configurable: true,
        value: [file],
      });
      await act(async () => {
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });

      await setFailNext("agent", true);
      await click(button("Send message"));
      await advance(700);
      expect(panel("agent").dataset.status).toBe("error");
      const failedCount = panelMessages("agent").length;

      await click(actionButton("Restore draft", "agent"));
      expect(textarea().value).toBe("Restore this");
      expect(
        panel("agent").querySelector(".stalker-attachment-name")?.textContent,
      ).toBe("notes.txt");
      expect(panelMessages("agent")).toHaveLength(failedCount - 2);
      expect(panel("agent").dataset.status).toBe("idle");

      const restoredUsers = panelMessages("agent").filter(
        (el) => el.dataset.role === "user",
      ).length;
      await act(async () => textarea().focus());
      await click(button("Send message"));
      expect(panelMessages("agent")).toHaveLength(failedCount);
      expect(
        panelMessages("agent").filter((el) => el.dataset.role === "user"),
      ).toHaveLength(restoredUsers + 1);

      await advance(1000);
      expect(lastAssistant("agent").dataset.messageStatus).toBe("completed");
    } finally {
      vi.useRealTimers();
    }
  });

  it("streams independent messages in a hidden tab", async () => {
    vi.useFakeTimers();
    try {
      await render(<StalkerComposerPreview />);
      await act(async () => textarea().focus());
      await typeInto(textarea(), "Agent hidden run");
      await click(button("Send message"));

      await click(button("Chat"));
      expect(panel("agent").dataset.status).toBe("generating");
      expect(panel("chat").dataset.status).toBe("idle");

      await act(async () => textarea().focus());
      await typeInto(textarea(), "Chat visible run");
      await click(button("Send message"));
      expect(panel("chat").dataset.status).toBe("generating");

      await advance(200);
      const agentPartial = lastAssistant("agent");
      expect(agentPartial.dataset.messageStatus).toBe("generating");
      expect(messageText(agentPartial).length).toBeGreaterThan(0);
      const chatPartial = lastAssistant("chat");
      expect(chatPartial.dataset.messageStatus).toBe("generating");
      expect(messageText(chatPartial).length).toBeGreaterThan(0);

      await advance(800);
      expect(lastAssistant("agent").dataset.messageStatus).toBe("completed");
      expect(lastAssistant("chat").dataset.messageStatus).toBe("completed");
      expect(messageText(lastAssistant("agent"))).not.toBe(
        messageText(lastAssistant("chat")),
      );
    } finally {
      vi.useRealTimers();
    }
  });
});
