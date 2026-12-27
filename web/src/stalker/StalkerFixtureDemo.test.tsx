// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isQuestion } from "./chat-history";
import { StalkerComposerPreview } from "./StalkerComposerPreview";
import { prepareMath } from "./StalkerRichText";

let container: HTMLDivElement;
let root: Root;

async function render() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(<StalkerComposerPreview />));
}

afterEach(async () => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  await act(async () => root?.unmount());
  container?.remove();
  localStorage.removeItem("stalker-agent-v1");
  localStorage.removeItem("stalker-activity-v1");
});

function isHiddenControl(el: Element): boolean {
  return el.closest('[inert], [aria-hidden="true"]') !== null;
}

function panel(tab: "agent" | "chat"): HTMLElement {
  const el = container.querySelector<HTMLElement>(
    `[data-stalker-panel="true"][data-tab="${tab}"]`,
  );
  if (!el) throw new Error(`panel not found: ${tab}`);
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

function button(label: string): HTMLButtonElement {
  const el = Array.from(
    container.querySelectorAll<HTMLButtonElement>(
      `button[aria-label="${label}"]`,
    ),
  ).find((candidate) => !isHiddenControl(candidate));
  if (!el) throw new Error(`button not found: ${label}`);
  return el;
}

async function click(element: HTMLElement) {
  await act(async () => element.click());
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

async function advance(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms);
  });
}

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

describe("Stalker fixture rich demo", () => {
  it("shows local progress, two demo source chips, and a source list", async () => {
    vi.useFakeTimers();
    await render();

    await act(async () => textarea().focus());
    await typeInto(textarea(), "Please search for workshop tips");
    await click(button("Send message"));

    let assistant = lastAssistant("agent");
    expect(assistant.dataset.messageStatus).toBe("generating");
    expect(
      assistant.querySelector('[data-progress-stage="searching"]'),
    ).not.toBeNull();
    expect(assistant.textContent).toContain("Searching demo sources");

    await advance(600);
    assistant = lastAssistant("agent");
    expect(
      assistant.querySelector('[data-progress-stage="reading"]'),
    ).not.toBeNull();

    await advance(600);
    assistant = lastAssistant("agent");
    expect(
      assistant.querySelector('[data-progress-stage="ready"]'),
    ).not.toBeNull();
    expect(assistant.querySelectorAll(".stalker-source-chip")).toHaveLength(2);
    expect(assistant.textContent).toContain("Demo sources");
    expect(assistant.textContent).toContain("https://example.com");
    expect(assistant.textContent).toContain(
      "https://www.iana.org/help/example-domains",
    );

    const details = assistant.querySelector<HTMLDetailsElement>(
      "details.stalker-source-details",
    );
    expect(details).not.toBeNull();
    expect(details?.open).toBe(false);
    await act(async () => details?.querySelector("summary")?.click());
    expect(details?.open).toBe(true);

    await advance(1300);
    assistant = lastAssistant("agent");
    expect(assistant.dataset.messageStatus).toBe("completed");
    expect(assistant.textContent).toContain("S1");
    expect(assistant.textContent).toContain("S2");
    expect(
      assistant.querySelector('button[aria-label="Copy reply"]'),
    ).not.toBeNull();
  });

  it("streams rich markdown over ~2.4s and shows attachment chips per message", async () => {
    // The fixture clock controls reveal timing, not real dynamic-import I/O.
    // Load the actual optional math renderer before advancing synthetic time.
    expect(await prepareMath()).toBeDefined();
    vi.useFakeTimers();
    await render();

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

    await act(async () => textarea().focus());
    await typeInto(textarea(), "Show markdown code table math");
    await click(button("Send message"));

    const sent = panelMessages("agent");
    const userMessage = sent[sent.length - 2];
    expect(
      userMessage?.querySelector(".stalker-message-attachment-name")
        ?.textContent,
    ).toBe("notes");
    expect(userMessage?.querySelector(".stalker-message-attachment")?.getAttribute("title")).toContain("notes.txt");
    expect(
      userMessage?.querySelector(".stalker-message-attachment-meta")
        ?.textContent,
    ).toContain("text/plain");

    await advance(200);
    let assistant = lastAssistant("agent");
    expect(assistant.dataset.messageStatus).toBe("generating");
    expect(messageText(assistant).length).toBeGreaterThan(0);

    await advance(1000);
    expect(lastAssistant("agent").dataset.messageStatus).toBe("generating");

    await advance(1175);
    const beforeComplete = lastAssistant("agent");
    expect(beforeComplete.dataset.messageStatus).toBe("generating");
    const beforeCompleteText = messageText(beforeComplete);
    expect(beforeCompleteText.length).toBeGreaterThan(0);

    await advance(25);
    assistant = lastAssistant("agent");
    expect(assistant.dataset.messageStatus).toBe("completed");
    expect(messageText(assistant)).toBe(beforeCompleteText);
    expect(assistant.querySelector("h2")?.textContent).toBe("Markdown demo");
    expect(assistant.querySelector(".stalker-table-scroll table")).not.toBeNull();
    expect(assistant.querySelector(".stalker-code-copy")).not.toBeNull();
    expect(assistant.querySelector(".katex")).not.toBeNull();
    expect(
      assistant
        .querySelector('a[href="https://example.com"]')
        ?.getAttribute("rel"),
    ).toBe("noopener noreferrer");
  });

  it("shows the jump-to-latest button only when away and scrolls smoothly on click", async () => {
    await render();
    const scroll = panel("agent").querySelector<HTMLElement>(
      '[data-testid="stalker-scroll-agent"]',
    );
    if (!scroll) throw new Error("agent scroll not found");
    Object.defineProperty(scroll, "scrollHeight", {
      configurable: true,
      value: 1000,
    });
    Object.defineProperty(scroll, "clientHeight", {
      configurable: true,
      value: 400,
    });
    scroll.scrollTop = 200;
    await act(async () => {
      scroll.dispatchEvent(new Event("scroll"));
    });
    const jump = panel("agent").querySelector<HTMLButtonElement>(
      'button[aria-label="Jump to latest"]',
    );
    expect(jump).not.toBeNull();

    vi.useFakeTimers();
    await click(jump as HTMLButtonElement);
    await advance(400);
    expect(scroll.scrollTop).toBe(600);
    vi.useRealTimers();
    expect(
      panel("agent").querySelector('button[aria-label="Jump to latest"]'),
    ).toBeNull();

    scroll.scrollTop = 580;
    await act(async () => {
      scroll.dispatchEvent(new Event("scroll"));
    });
    expect(
      panel("agent").querySelector('button[aria-label="Jump to latest"]'),
    ).toBeNull();
  });
});

describe("Agent activity", () => {
  it("keeps one finding, the Agent selection and the reader position separate from Chat", async () => {
    vi.useFakeTimers();
    await render();
    const input = textarea();
    await act(async () => input.focus());
    await typeInto(input, "Saturday");
    input.setSelectionRange(3, 3);
    const feed = panel("agent").querySelector<HTMLElement>(".stalker-panel-scroll")!;
    Object.defineProperties(feed, {scrollHeight: {value: 1200}, clientHeight: {value: 400}});
    feed.scrollTop = 120;
    await act(async () => { feed.dispatchEvent(new Event("scroll")); });
    await advance(6500);
    expect(document.activeElement).toBe(input);
    expect(input.selectionStart).toBe(3);
    expect(input.value).toBe("Saturday");
    expect(feed.scrollTop).toBe(120);
    expect(panel("agent").querySelector(".activity-unread")).toBeTruthy();
    await typeInto(input, "Saturday afternoon");
    await advance(6500);
    expect(feed.querySelectorAll('[data-message-id="studio-finding"]')).toHaveLength(1);
    expect(panel("chat").querySelector(".agent-reference")).toBeNull();
  });

  it("retains the list offset and keeps replies scoped to the selected task", async () => {
    await render();
    await typeInto(textarea(), "Agent text");
    await click(button("Open Activity"));
    const rows = container.querySelector<HTMLElement>(".activity-rows")!;
    const tasks = rows.querySelectorAll<HTMLButtonElement>(".activity-row");
    rows.scrollTop = 452;
    await click(tasks[8]);
    await typeInto(textarea(), "Cover B");
    await click(button("Back to Activity"));
    expect(rows.scrollTop).toBe(452);
    await click(tasks[7]);
    expect(textarea().value).toBe("");
    await click(button("Back to Activity"));
    await click(tasks[8]);
    expect(textarea().value).toBe("Cover B");
    await click(button("Send message"));
    expect(tasks[8].textContent).toContain("Working");
    await click(button("Back to Activity"));
    await click(button("Close Activity"));
    expect(textarea().value).toBe("Agent text");
  });
});

describe("Agent and Activity reload", () => {
  async function reload() {
    window.dispatchEvent(new Event("pagehide"));
    await act(async () => root.unmount());
    container.remove();
    await render();
  }

  it("restores the separate drafts, task events and one unread finding behind Activity", async () => {
    vi.useFakeTimers();
    await render();
    await typeInto(textarea(), "Agent draft");
    await click(button("Open Activity"));
    await click(container.querySelectorAll<HTMLButtonElement>(".activity-row")[8]);
    await typeInto(textarea(), "Blue cover");
    await click(button("Send message"));
    await typeInto(textarea(), "Follow up");
    await advance(6500);
    expect(panel("agent").dataset.unread).toBe("true");
    await reload();
    await advance(7000);
    expect(textarea().value).toBe("Agent draft");
    expect(panel("agent").dataset.unread).toBe("true");
    expect(panel("agent").querySelectorAll('[data-message-id="studio-finding"] .agent-reference')).toHaveLength(1);
    expect(localStorage.getItem("stalker-chat-history-v1")).not.toContain("Agent draft");
    await click(button("Open Activity"));
    await click(container.querySelectorAll<HTMLButtonElement>(".activity-row")[8]);
    expect(container.querySelector(".activity-status")?.textContent).toBe("Working");
    expect(container.querySelector(".activity-progress")?.textContent).toContain("Blue cover");
    expect(textarea().value).toBe("Follow up");
  });

  it("stops an interrupted Agent reply and removes its pending progress on reload", async () => {
    vi.useFakeTimers();
    await render();
    await typeInto(textarea(), "search for workshop tips");
    await click(button("Send message"));
    expect(lastAssistant("agent").dataset.messageStatus).toBe("generating");
    await reload();
    expect(lastAssistant("agent").dataset.messageStatus).toBe("stopped");
    expect(lastAssistant("agent").dataset.messageProgress).toBeUndefined();
    expect(panel("agent").querySelector(".agent-reference")).toBeTruthy();
  });

  it.each(["Approve", "Reject"])("records %s only once across surfaces and reload", async (choice) => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await render();
    const card = () => panel("agent").querySelector(".decision-card")!;
    expect(card().textContent).toContain("10:30 to 10:45");
    expect(card().textContent).toContain("No invitations will be sent.");
    const controls = Array.from(card().querySelectorAll<HTMLButtonElement>("button"));
    const chosen = controls.find(el => el.textContent?.trim() === choice)!;
    expect(controls.map(el => el.textContent)).toEqual(["Approve", "Reject"]);
    chosen.focus();
    await act(async () => {
      chosen.click();
      chosen.click();
      controls.find(el => el !== chosen)!.click();
    });
    expect(document.activeElement).toBe(card());
    expect(card().querySelectorAll("button:enabled")).toHaveLength(0);
    await reload();
    expect(card().querySelector('[aria-pressed="true"]')?.textContent).toBe(choice);
    const result = choice === "Approve" ? "Approved" : "Rejected";
    await click(button("Open Activity"));
    await click(container.querySelector<HTMLButtonElement>(".activity-row")!);
    expect(container.querySelector(".activity-progress")?.textContent).toContain(result);
    expect(container.querySelectorAll(".activity-progress li")).toHaveLength(3);
    expect(container.querySelectorAll(".activity-progress .decision-card button:enabled")).toHaveLength(0);
  });

  it("keeps a dismissed rejection pending", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    await render();
    await click(panel("agent").querySelector<HTMLButtonElement>(".decision-card button:last-child")!);
    await reload();
    expect(panel("agent").querySelectorAll(".decision-card button:enabled")).toHaveLength(2);
    expect(JSON.parse(localStorage.getItem("stalker-activity-v1")!).tasks[0].events).toHaveLength(2);
  });

  it("locks only the chosen question across rapid taps and reload", async () => {
    await render();
    const picker = () => panel("agent").querySelector(".question-card:not(.decision-card)")!;
    const choices = picker().querySelectorAll("button");
    expect(choices).toHaveLength(3);
    await act(async () => { choices[1].click(); choices[0].click(); });
    await reload();
    expect(picker().querySelector('[aria-pressed="true"]')?.textContent).toBe("Small groups");
    expect(picker().querySelectorAll("button:enabled")).toHaveLength(0);
    expect(panel("agent").querySelectorAll(".decision-card button:enabled")).toHaveLength(2);
    expect(panel("chat").querySelector(".question-card")).toBeNull();
    expect(JSON.parse(localStorage.getItem("stalker-activity-v1")!).tasks[0].events).toHaveLength(2);
  });

  it("validates question fields and option bounds", () => {
    expect(isQuestion({ prompt: " ", options: ["A", "B"] })).toBe(false);
    for (const count of [2, 3, 4, 5]) {
      expect(isQuestion({prompt: "Pick", options: Array.from({length: count}, (_, i) => String(i)), selected: count - 1})).toBe(true);
    }
    for (const options of [[], ["A"], ["A", " B ", "b"], ["", "a"], ["x", 2], [..."abcdef"]]) {
      expect(isQuestion({ prompt: "Pick", options })).toBe(false);
    }
    for (const selected of [null, -1, 0.5, 2, "1"]) {
      expect(isQuestion({ prompt: "Pick", options: ["A", "B"], selected })).toBe(false);
    }
  });

  it("recovers from malformed storage without rendering untrusted task statuses", async () => {
    localStorage.setItem("stalker-agent-v1", "{");
    await render();
    const state = JSON.parse(localStorage.getItem("stalker-activity-v1")!);
    state.tasks[0].events[1].status = "unknown";
    localStorage.setItem("stalker-activity-v1", JSON.stringify(state));
    await reload();
    expect(panel("agent").querySelector(".agent-reference")?.textContent).toContain("Needs approval");
    expect(textarea().value).toBe("");
  });
});

describe("Polished Agent", () => {
  async function freshAgent() {
    localStorage.removeItem("stalker-chat-history-v1");
    history.replaceState(null, "", "#agent");
    await render();
  }

  it("keeps one Activity trigger on the mascot and returns to the draft", async () => {
    await freshAgent();
    await typeInto(textarea(), "Keep this draft");
    const frog = button("Open Activity");
    expect(frog.querySelectorAll(".frog-pupil")).toHaveLength(2);
    expect(container.querySelectorAll('[aria-label="Open Activity"]')).toHaveLength(1);
    await click(frog);
    expect(frog.disabled).toBe(true);
    await click(button("Close Activity"));
    expect(textarea().value).toBe("Keep this draft");
    expect(button("Open Activity")).toBe(frog);
  });

  it("sends several files without an empty bubble and retains file metadata", async () => {
    await freshAgent();
    const input = panel("agent").querySelector<HTMLInputElement>('input[type="file"]')!;
    const files = [
      new File([], "Sample-data.csv", { type: "text/csv" }),
      new File([], "A long synthetic filename for another document.pdf", { type: "application/pdf" }),
      new File([], "remove.txt", { type: "text/plain" }),
    ];
    Object.defineProperty(input, "files", { configurable: true, value: files });
    await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
    await click(button("Remove attachment remove.txt"));
    await click(button("Send message"));
    const sent = panelMessages("agent").at(-2)!;
    expect(sent.querySelector(".stalker-message-bubble")).toBeNull();
    expect(sent.querySelectorAll(".stalker-message-attachment")).toHaveLength(2);
    expect(sent.querySelector('[data-sheet="true"]')).toBeTruthy();
    expect(sent.textContent).toContain("CSV File");
    expect(sent.textContent).toContain("text/csv");
    expect(sent.textContent).toContain("A long synthetic filename for another document");
    expect(sent.querySelectorAll(".stalker-message-attachment")[1].getAttribute("title")).toContain(files[1].name);
    expect(sent.querySelector(".stalker-message-attachment-name")?.textContent).toBe("Sample-data");
    expect(sent.textContent).not.toContain("remove.txt");
  });

  it("places the file list before its matching text and leaves unopened threads searchable", async () => {
    await freshAgent();
    const sent = panelMessages("agent").find(m => m.querySelector(".stalker-message-attachments"))!;
    expect(sent.querySelector(".stalker-message-attachments + .stalker-message-bubble")).toBeTruthy();
    expect(container.querySelectorAll('[data-stalker-panel][data-tab="chat"]')).toHaveLength(1);
    await click(button("Open chat history"));
    const garden = Array.from(container.querySelectorAll<HTMLButtonElement>(".stalker-drawer-thread"))
      .find(row => row.textContent?.includes("balcony"))!;
    await click(garden);
    expect(container.querySelector('[data-stalker-panel][data-active="true"]')?.textContent).toContain("rosemary");
  });
});
