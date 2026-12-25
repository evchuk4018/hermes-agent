// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  HISTORY_STORAGE_KEY,
  createThread,
  drawerThreads,
  loadHistory,
  saveHistory,
  type HistoryState,
  type HistoryThread,
} from "./chat-history";
import type { StalkerMessage } from "./types";

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  localStorage.clear();
});

function msg(
  id: string,
  role: StalkerMessage["role"],
  content: string,
  status: StalkerMessage["status"] = "completed",
): StalkerMessage {
  return { id, role, content, status };
}

describe("createThread", () => {
  it("returns a default thread", () => {
    const before = Date.now();
    const thread = createThread("thread-1");
    expect(thread.id).toBe("thread-1");
    expect(thread.title).toBe("");
    expect(thread.pinned).toBe(false);
    expect(thread.updatedAt).toBeGreaterThanOrEqual(before);
    expect(thread.messages).toEqual([]);
    expect(thread.draft).toBe("");
    expect(thread.attachments).toEqual([]);
    expect(thread.modelId).toBe("fixture-flash");
    expect(thread.scrollTop).toBeNull();
  });

  it("accepts seed messages and a title", () => {
    const thread = createThread(
      "thread-2",
      [msg("m1", "user", "Hello there")],
      "Greeting",
    );
    expect(thread.title).toBe("Greeting");
    expect(thread.messages).toHaveLength(1);
    expect(thread.messages[0].content).toBe("Hello there");
  });
});

describe("history persistence", () => {
  it("round-trips draft, attachments, model, scroll, selection, and pinned", () => {
    const thread = createThread("thread-1", [msg("m1", "user", "Draft thread")]);
    thread.draft = "unfinished text";
    thread.attachments = [
      { id: "a1", name: "notes.txt", sizeBytes: 12, kind: "text/plain" },
    ];
    thread.modelId = "fixture-think";
    thread.scrollTop = 240;
    thread.pinned = true;
    const state: HistoryState = { threads: [thread], selected: "thread-1" };

    saveHistory(state);
    expect(loadHistory()).toEqual(state);
  });

  it("normalizes generating messages to stopped and drops progress", () => {
    const generating: StalkerMessage = {
      id: "m1",
      role: "assistant",
      content: "partial",
      status: "generating",
      progress: "reading",
    };
    const state: HistoryState = {
      threads: [createThread("t1", [generating])],
      selected: "t1",
    };
    saveHistory(state);

    const loaded = loadHistory();
    expect(loaded).not.toBeNull();
    const message = loaded!.threads[0].messages[0];
    expect(message.status).toBe("stopped");
    expect(message.progress).toBeUndefined();
  });

  it("returns null for missing, malformed, or wrong-version storage", () => {
    expect(loadHistory()).toBeNull();

    localStorage.setItem(HISTORY_STORAGE_KEY, "{not json");
    expect(loadHistory()).toBeNull();

    localStorage.setItem(
      HISTORY_STORAGE_KEY,
      JSON.stringify({ version: 2, threads: [], selected: "" }),
    );
    expect(loadHistory()).toBeNull();

    localStorage.setItem(
      HISTORY_STORAGE_KEY,
      JSON.stringify({ version: 1, threads: "bad", selected: "x" }),
    );
    expect(loadHistory()).toBeNull();
  });

  it("rejects duplicate thread IDs", () => {
    const state: HistoryState = {
      threads: [createThread("dup"), createThread("dup")],
      selected: "dup",
    };
    saveHistory(state);
    expect(loadHistory()).toBeNull();
  });

  it("rejects a selection that does not exist", () => {
    const state: HistoryState = {
      threads: [createThread("t1")],
      selected: "missing",
    };
    saveHistory(state);
    expect(loadHistory()).toBeNull();
  });
});

describe("drawerThreads", () => {
  it("sorts by updatedAt descending", () => {
    const oldThread: HistoryThread = {
      ...createThread("old"),
      updatedAt: 100,
    };
    const newThread: HistoryThread = {
      ...createThread("new"),
      updatedAt: 300,
    };
    const middleThread: HistoryThread = {
      ...createThread("middle"),
      updatedAt: 200,
    };
    const result = drawerThreads({
      threads: [oldThread, newThread, middleThread],
      selected: "new",
    });
    expect(result.map((thread) => thread.id)).toEqual([
      "new",
      "middle",
      "old",
    ]);
  });

  it("derives title from the first actual user message", () => {
    const thread = createThread("t1", [
      msg("m0", "assistant", "Welcome"),
      msg("m1", "user", "   "),
      msg("m2", "user", "  Why is the sky blue?  "),
    ]);
    const [entry] = drawerThreads({ threads: [thread], selected: "t1" });
    expect(entry.title).toBe("Why is the sky blue?");
  });

  it("falls back to New chat when there is no title or user message", () => {
    const thread = createThread("t1", [msg("m1", "assistant", "Hello")]);
    const [entry] = drawerThreads({ threads: [thread], selected: "t1" });
    expect(entry.title).toBe("New chat");
  });

  it("prefers an explicit title and truncates long derived titles", () => {
    const explicit = createThread(
      "t1",
      [msg("m1", "user", "ignored")],
      "Pinned notes",
    );
    const longMessage = "word ".repeat(30);
    const derived = createThread("t2", [msg("m1", "user", longMessage)]);

    const result = drawerThreads({
      threads: [explicit, derived],
      selected: "t1",
    });
    const byId = Object.fromEntries(result.map((entry) => [entry.id, entry]));
    expect(byId.t1.title).toBe("Pinned notes");
    expect(byId.t2.title.length).toBeLessThanOrEqual(60);
    expect(byId.t2.title.endsWith("…")).toBe(true);
  });

  it("builds preview and searchable from all actual message content", () => {
    const thread = createThread("t1", [
      msg("m1", "user", "First question about planets"),
      msg("m2", "assistant", "Detailed answer about orbits"),
    ]);
    thread.attachments = [{ id: "a1", name: "draft.md" }];
    const [entry] = drawerThreads({ threads: [thread], selected: "t1" });
    expect(entry.preview).toBe("Detailed answer about orbits");
    expect(entry.searchable).toContain("First question about planets");
    expect(entry.searchable).toContain("Detailed answer about orbits");
    expect(entry.searchable).toContain("draft.md");
  });

  it("reflects updated messages saved after a previous load", () => {
    const thread = createThread("t1", [msg("m1", "user", "Old message")]);
    saveHistory({ threads: [thread], selected: "t1" });

    const firstLoad = loadHistory();
    expect(firstLoad).not.toBeNull();
    expect(drawerThreads(firstLoad!)[0].searchable).toContain("Old message");

    const updated = firstLoad!.threads[0];
    updated.messages = [
      ...updated.messages,
      msg("m2", "assistant", "Fresh reply"),
    ];
    updated.updatedAt += 50;
    saveHistory({ ...firstLoad!, threads: [updated] });

    const secondLoad = loadHistory();
    expect(secondLoad).not.toBeNull();
    const [entry] = drawerThreads(secondLoad!);
    expect(entry.preview).toBe("Fresh reply");
    expect(entry.searchable).toContain("Old message");
    expect(entry.searchable).toContain("Fresh reply");
  });
});
