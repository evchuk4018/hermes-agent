// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StalkerRichText } from "./StalkerRichText";

let container: HTMLDivElement;
let root: Root;

async function render(content: string) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(<StalkerRichText content={content} />));
}

afterEach(async () => {
  vi.restoreAllMocks();
  await act(async () => root?.unmount());
  container?.remove();
});

describe("StalkerRichText", () => {
  it("sanitizes raw HTML, unsafe links, and remote images", async () => {
    await render(
      [
        "<script>alert('xss')</script>",
        "",
        '<iframe src="https://evil.test"></iframe>',
        "",
        "![Remote cat](https://evil.test/cat.png)",
        "",
        "[blocked](javascript:alert(1)) [data](data:text/html,hi) [safe](https://example.com/docs)",
      ].join("\n"),
    );

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("iframe")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("[Image: Remote cat]");

    const anchors = Array.from(container.querySelectorAll("a"));
    expect(anchors).toHaveLength(1);
    expect(anchors[0]?.getAttribute("href")).toBe("https://example.com/docs");
    expect(anchors[0]?.getAttribute("target")).toBe("_blank");
    expect(anchors[0]?.getAttribute("rel")).toBe("noopener noreferrer");
    expect(container.querySelector('a[href^="javascript:"]')).toBeNull();
    expect(container.querySelector('a[href^="data:"]')).toBeNull();
    expect(container.textContent).toContain("blocked");
    expect(container.textContent).toContain("data");
  });

  it("renders rich markdown, tables, code, and math safely", async () => {
    await render(
      [
        "## Heading",
        "",
        "**Bold** and `inline`",
        "",
        "- one",
        "- two",
        "",
        "```ts",
        "const x = 1;",
        "```",
        "",
        "| A | B |",
        "| --- | --- |",
        "| 1 | 2 |",
        "",
        "Math $a^2 + b^2 = c^2$",
        "",
        "$$",
        "E = mc^2",
        "$$",
      ].join("\n"),
    );

    // Wait for the real split KaTeX module, including its stylesheet.
    await act(async () => { await vi.dynamicImportSettled(); });
    expect(container.querySelector("h2")?.textContent).toBe("Heading");
    expect(container.querySelector("strong")?.textContent).toBe("Bold");
    expect(container.querySelector("code")?.textContent).toBe("inline");
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelector("pre code")?.textContent).toContain(
      "const x = 1;",
    );
    expect(container.querySelector(".stalker-table-scroll table")).not.toBeNull();
    expect(
      container.querySelector(".stalker-code-copy")?.getAttribute("aria-label"),
    ).toBe("Copy code");
    expect(container.querySelector(".katex")).not.toBeNull();
    expect(container.querySelector(".katex-display")).not.toBeNull();
  });

  it("preserves previous word nodes while revealing only newly streamed words", async () => {
    await render("");
    await act(async () => root.render(<StalkerRichText content="First words" flow />));
    const first = container.querySelector(".stalker-flow-word");
    expect(first?.textContent).toBe("First");
    await act(async () => root.render(<StalkerRichText content="First words then more" flow />));
    expect(container.querySelector(".stalker-flow-word")).toBe(first);
    expect(container.querySelectorAll(".stalker-flow-word")).toHaveLength(4);
    expect(container.textContent).toBe("First words then more");
    await act(async () => root.render(<StalkerRichText content={"First words\n\n```ts\nconst x = 1;\n```"} flow />));
    expect(container.querySelector("pre .stalker-flow-word")).toBeNull();
    expect(container.querySelector("pre code")?.textContent).toContain("const x = 1;");
  });

  it("copies fenced code from the compact copy button", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    await render(["```", "const answer = 42;", "```"].join("\n"));
    const copyButton =
      container.querySelector<HTMLButtonElement>(".stalker-code-copy");
    expect(copyButton).not.toBeNull();

    await act(async () => copyButton?.click());
    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText.mock.calls[0]?.[0]).toContain("const answer = 42;");
    expect(copyButton?.textContent).toBe("Copied");
  });
});
