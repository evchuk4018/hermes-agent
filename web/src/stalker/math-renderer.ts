import { unified } from "unified";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";

const math = unified().use(rehypeKatex, { trust: false });

// Only the sanitized HAST from StalkerRichText reaches this stage.
export function render(tree: Parameters<typeof math.runSync>[0]) {
  return math.runSync(tree);
}
