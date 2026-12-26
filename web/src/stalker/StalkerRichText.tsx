import {
  memo,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Fragment, jsx, jsxs } from "react/jsx-runtime";
import { Check, Copy } from "lucide-react";
import { unified } from "unified";
import remarkParse from "remark-parse";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import remarkRehype from "remark-rehype";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import { toJsxRuntime } from "hast-util-to-jsx-runtime";

const codeClassNameRule: [string, RegExp, string, string] = [
  "className",
  /^language-./,
  "math-inline",
  "math-display",
];

const sanitizeSchema = {
  ...defaultSchema,
  attributes: {
    ...defaultSchema.attributes,
    code: [
      ...(defaultSchema.attributes?.code ?? []).filter(
        (attribute) =>
          !(Array.isArray(attribute) && attribute[0] === "className"),
      ),
      codeClassNameRule,
    ],
  },
};

const markdownProcessor = unified()
  .use(remarkParse)
  .use(remarkGfm)
  .use(remarkMath)
  .use(remarkRehype)
  .use(
    rehypeSanitize,
    sanitizeSchema as unknown as Parameters<typeof rehypeSanitize>[0],
  );

type MathExtension = typeof import("./math-renderer");
let mathReady: MathExtension | undefined;
let pending: Promise<MathExtension | undefined> | undefined;

// Loading the optional renderer must never blank out a message. The base
// pipeline already sanitizes math as code, even if a chunk fails to load.
export function prepareMath() {
  pending ??= import("./math-renderer").then(module => {
    mathReady = module;
    return module;
  }).catch(() => {
    pending = undefined;
    return undefined;
  });
  return pending;
}

interface HastNodeLike {
  type?: string;
  value?: string;
  children?: HastNodeLike[];
  properties?: { className?: unknown };
}

interface NodeProps {
  node?: HastNodeLike;
  children?: ReactNode;
}

interface LinkProps extends NodeProps {
  href?: unknown;
  title?: unknown;
}

interface ImageProps {
  node?: HastNodeLike;
  alt?: unknown;
}

function hastText(node: HastNodeLike | undefined): string {
  if (!node) return "";
  if (typeof node.value === "string") return node.value;
  if (!node.children) return "";
  return node.children.map(hastText).join("");
}

function sanitizeLinkHref(href: unknown): string | null {
  if (typeof href !== "string") return null;
  const trimmed = href.trim();
  if (!trimmed) return null;
  try {
    const url = new URL(trimmed);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return trimmed;
  } catch {
    return null;
  }
}

function SafeLink({ href, title, children }: LinkProps) {
  const safeHref = sanitizeLinkHref(href);
  if (!safeHref) {
    return <span className="stalker-richtext-link-blocked">{children}</span>;
  }
  return (
    <a
      href={safeHref}
      target="_blank"
      rel="noopener noreferrer"
      title={typeof title === "string" ? title : undefined}
    >
      {children}
    </a>
  );
}

function SafeImage({ alt }: ImageProps) {
  const altText = typeof alt === "string" ? alt.trim() : "";
  return (
    <span className="stalker-richtext-image-alt">
      {altText ? `[Image: ${altText}]` : "[Image]"}
    </span>
  );
}

function ScrollTable({ children }: NodeProps) {
  return (
    <div className="stalker-table-scroll">
      <table>{children}</table>
    </div>
  );
}

function CodeBlock({ node, children }: NodeProps) {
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

  const copyCode = () => {
    const clipboard =
      typeof navigator !== "undefined" ? navigator.clipboard : undefined;
    if (!clipboard?.writeText) return;
    void clipboard
      .writeText(hastText(node))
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

  const classes = node?.children?.[0]?.properties?.className;
  const language = Array.isArray(classes)
    ? classes.find((value): value is string => typeof value === "string" && value.startsWith("language-"))?.slice(9)
    : undefined;
  return (
    <div className="stalker-code-block">
      <div className="stalker-code-header">
        <span>{language || "code"}</span>
        <button
          type="button"
          className="stalker-code-copy stalker-soft-copy"
          data-copied={copied}
          aria-label="Copy code"
          onClick={copyCode}
        >
          <span className="stalker-copy-glyphs">
            <Copy size={13} strokeWidth={1.5} className="stalker-copy-glyph" aria-hidden="true" />
            <Check size={14} strokeWidth={1.8} className="stalker-check-glyph" aria-hidden="true" />
          </span>
          <span className="stalker-copy-caption">{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <pre>{children}</pre>
    </div>
  );
}

const components = {
  a: SafeLink,
  img: SafeImage,
  pre: CodeBlock,
  table: ScrollTable,
};

type ToJsxOptions = NonNullable<Parameters<typeof toJsxRuntime>[1]>;
type JsxComponents = NonNullable<ToJsxOptions["components"]>;
type HastRoot = Parameters<typeof toJsxRuntime>[0];

// Render stable, individually revealed words only for live messages. The
// Markdown and math AST is already sanitized. Leave code, tables and KaTeX
// untouched, so their geometry and copy text remain stable.
interface FlowNode {
  type: string;
  value?: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: FlowNode[];
}
const noWordFlow = new Set(["pre", "code", "table", "math", "svg", "mjx-container"]);
function addWordFlow(node: FlowNode, inheritedSkip = false): void {
  if (!node.children) return;
  const classes = node.properties?.className;
  const skip = inheritedSkip || noWordFlow.has(node.tagName ?? "") ||
    (Array.isArray(classes) && classes.some((c) => typeof c === "string" && c.startsWith("katex")));
  if (skip) return;
  node.children = node.children.flatMap((child): FlowNode[] => {
    if (child.type === "text" && child.value) {
      return child.value.split(/(\s+)/).filter(Boolean).map((part) =>
        /^\s+$/.test(part) ? { type: "text", value: part } : {
          type: "element", tagName: "span", properties: { className: ["stalker-flow-word"] },
          children: [{ type: "text", value: part }],
        },
      );
    }
    addWordFlow(child, false);
    return [child];
  });
}

function renderMarkdown(content: string, flow: boolean, math?: MathExtension): ReactNode {
  const tree = markdownProcessor.parse(content);
  const sanitized = markdownProcessor.runSync(tree);
  const hast = (math ? math.render(sanitized) : sanitized) as unknown as HastRoot;
  if (flow) addWordFlow(hast as unknown as FlowNode);
  return toJsxRuntime(hast, {
    Fragment,
    jsx,
    jsxs,
    components: components as unknown as JsxComponents,
    passKeys: true,
    passNode: true,
  });
}

export interface StalkerRichTextProps {
  content: string;
  className?: string;
  flow?: boolean;
}

export const StalkerRichText = memo(function StalkerRichText({
  content,
  className,
  flow = false,
}: StalkerRichTextProps) {
  const needsMath = content.includes("$") || (content.includes("math") && /(`{3}|~{3})/.test(content));
  const [math, setMath] = useState(() => mathReady);
  useEffect(() => {
    if (!needsMath || math) return;
    let live = true;
    void prepareMath().then(module => { if (live) setMath(module); });
    return () => { live = false; };
  }, [needsMath, math]);
  const rendered = useMemo(() => renderMarkdown(content, flow, needsMath ? math : undefined),
    [content, flow, math, needsMath]);
  return (
    <div className={`stalker-richtext${className ? ` ${className}` : ""}`}>
      {rendered}
    </div>
  );
});
