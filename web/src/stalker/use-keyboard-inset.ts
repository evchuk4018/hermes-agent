import { useEffect, useState } from "react";
import { computeKeyboardInset } from "../lib/keyboard-inset";

export function useStalkerKeyboardInset(): number {
  const [inset, setInset] = useState(0);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const viewport = window.visualViewport;
    if (!viewport) return;

    const update = () => {
      setInset(
        computeKeyboardInset(
          { height: viewport.height, offsetTop: viewport.offsetTop },
          window.innerHeight,
        ),
      );
    };

    update();
    viewport.addEventListener("resize", update);
    viewport.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    return () => {
      viewport.removeEventListener("resize", update);
      viewport.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  return inset;
}
