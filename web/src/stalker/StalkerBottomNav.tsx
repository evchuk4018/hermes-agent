import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { StalkerTab } from "./types";
import "./stalker-bottom-nav.css";

const TABS: { id: StalkerTab; label: string }[] = [
  { id: "agent", label: "Agent" },
  { id: "chat", label: "Chat" },
];

const MORPH_DURATION_MS = 520;
const FROG_EYE_RADIUS = 1.8;
const EYE_CENTERS: [number, number][] = [
  [6.5, 7.4],
  [17.5, 7.4],
];

// Start point followed by 12 cubic segments (c1x, c1y, c2x, c2y, x, y).
const FLOWER_COORDS: number[] = [
  16.185, 4.751,
  18.012, 4.48, 19.819, 5.353, 20.743, 6.952,
  21.666, 8.552, 21.518, 10.553, 20.37, 12,
  21.518, 13.447, 21.666, 15.448, 20.743, 17.048,
  19.819, 18.647, 18.012, 19.52, 16.185, 19.249,
  15.506, 20.967, 13.847, 22.095, 12, 22.095,
  10.153, 22.095, 8.494, 20.967, 7.815, 19.249,
  5.988, 19.52, 4.181, 18.647, 3.257, 17.048,
  2.334, 15.448, 2.482, 13.447, 3.63, 12,
  2.482, 10.553, 2.334, 8.552, 3.257, 6.952,
  4.181, 5.353, 5.988, 4.48, 7.815, 4.751,
  8.494, 3.033, 10.153, 1.905, 12, 1.905,
  13.847, 1.905, 15.506, 3.033, 16.185, 4.751,
];

const FROG_COORDS: number[] = [
  15, 7.3,
  15.4, 3.5, 19, 2.8, 21, 6,
  22.1, 8, 20.9, 10, 21.6, 11.4,
  22.3, 13, 22.3, 14.8, 21.6, 16.2,
  20.5, 18.5, 18.5, 19.7, 16.2, 20,
  14.5, 20.3, 13, 20.4, 12, 20.4,
  10.5, 20.4, 9, 20.3, 7.8, 20,
  5.5, 19.7, 3.5, 18.5, 2.4, 16.2,
  1.7, 14.8, 1.7, 13, 2.4, 11.4,
  3.1, 10, 1.9, 8, 3, 6,
  5, 2.8, 8.6, 3.5, 9, 7.3,
  9.4, 8, 10.7, 7.2, 12, 7.2,
  13.3, 7.2, 14.6, 8, 15, 7.3,
];

const round3 = (value: number) => Math.round(value * 1000) / 1000;

const smoothstep = (t: number) => t * t * (3 - 2 * t);
const clamp01 = (n: number) => Math.max(0, Math.min(1, n));
const phase = (p: number, start: number, end: number) =>
  clamp01((p - start) / (end - start));

// A traveling deformation, rather than having every petal move in lockstep.
// Endpoints are exact; the ripple exists only while the silhouette is moving.
function liquidCoordinate(x: number, y: number, fx: number, fy: number, p: number) {
  const energy = Math.sin(Math.PI * p);
  const amount = clamp01(p + 0.22 * energy * (y - 12) / 12);
  const px = x + (fx - x) * amount;
  const py = y + (fy - y) * amount;
  const angle = Math.atan2(py - 12, px - 12);
  const ripple = 0.085 * energy * energy * Math.sin(3 * angle - 2 * Math.PI * p);
  return [round3(px + (px - 12) * ripple), round3(py + (py - 12) * ripple)];
}


function buildMorphPath(progress: number): string {
  const coords: number[] = new Array(FLOWER_COORDS.length);
  for (let i = 0; i < FLOWER_COORDS.length; i += 2) {
    const [x, y] = liquidCoordinate(
      FLOWER_COORDS[i], FLOWER_COORDS[i + 1],
      FROG_COORDS[i], FROG_COORDS[i + 1], progress,
    );
    coords[i] = x;
    coords[i + 1] = y;
  }

  let d = `M${coords[0]} ${coords[1]}`;
  let index = 2;
  for (let segment = 0; segment < 12; segment += 1) {
    d += ` C${coords[index]} ${coords[index + 1]} ${coords[index + 2]} ${coords[index + 3]} ${coords[index + 4]} ${coords[index + 5]}`;
    index += 6;
  }
  d += " Z";

  const eyeT = phase(progress, 0.52, 0.88);
  const radius = round3(FROG_EYE_RADIUS * smoothstep(eyeT));
  if (radius > 0) {
    for (const [cx, cy] of EYE_CENTERS) {
      const left = round3(cx - radius);
      const right = round3(cx + radius);
      d += ` M${left} ${cy} A${radius} ${radius} 0 1 0 ${right} ${cy} A${radius} ${radius} 0 1 0 ${left} ${cy} Z`;
    }
  }

  return d;
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function AgentIcon({ active }: { active: boolean }) {
  const clipId = useId();
  const initialProgress = active ? 1 : 0;
  const [progress, setProgress] = useState(initialProgress);
  const progressRef = useRef(initialProgress);
  const frameRef = useRef<number | null>(null);

  useEffect(() => {
    const target = active ? 1 : 0;
    const from = progressRef.current;

    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }

    if (prefersReducedMotion() || from === target) {
      progressRef.current = target;
      setProgress(target);
      return;
    }

    let startTime: number | null = null;
    const tick = (now: number) => {
      if (startTime === null) startTime = now;
      const elapsed = now - startTime;
      const duration = Math.max(160, MORPH_DURATION_MS * Math.abs(target - from));
      const t = Math.min(1, elapsed / duration);
      const eased = smoothstep(t);
      const next = from + (target - from) * eased;
      progressRef.current = next;
      setProgress(next);
      if (t < 1) {
        frameRef.current = requestAnimationFrame(tick);
      } else {
        frameRef.current = null;
        progressRef.current = target;
        setProgress(target);
      }
    };

    frameRef.current = requestAnimationFrame(tick);

    return () => {
      if (frameRef.current !== null) {
        cancelAnimationFrame(frameRef.current);
        frameRef.current = null;
      }
    };
  }, [active]);

  const p = prefersReducedMotion() ? (active ? 1 : 0) : progress;
  const silhouette = buildMorphPath(p);

  // Surface tension first pulls the flower inward, then the new head swells
  // and settles. The bend and droplets retrace the same path on deselection.
  const energy = Math.sin(Math.PI * p);
  const squash = 0.22 * energy * Math.cos(3 * Math.PI * p);
  const lift = -2.6 * Math.sin(Math.PI * phase(p, 0.12, 0.92));
  const sx = 1 + squash;
  const sy = 1 - 0.74 * squash;
  const angle = 7 * energy * Math.sin(2 * Math.PI * p);
  const transform = `translate(12 ${round3(12 + lift)}) rotate(${round3(angle)}) scale(${round3(sx)} ${round3(sy)}) translate(-12 -12)`;

  // Green frog liquid rises along a rolling meniscus; both eye holes are part of
  // the clipping silhouette, so they stay genuinely transparent.
  const fill = smoothstep(phase(p, 0.09, 0.87));
  const level = 28 - 34 * fill;
  const wave = 3.6 * energy;
  const crest = wave * Math.sin(2.5 * Math.PI * p);
  const liquid = `M-8 ${round3(level + crest)}
    C-1 ${round3(level - wave)} 3 ${round3(level - wave)} 10 ${round3(level)}
    S19 ${round3(level + wave)} 24 ${round3(level - crest)}
    S31 ${round3(level - wave)} 32 ${round3(level)}
    V34 H-8 Z`;
  const outline = 1.8 * (1 - smoothstep(phase(p, 0.56, 0.96)));

  // Tiny ballistic droplets detach from the swelling head, curl up and
  // disappear before the icon settles. No particles survive at rest.
  const droplets = [
    { start: 0.33, end: 0.84, x: 6, dx: -6.1, y: 8, height: 11.4, radius: 1.35 },
    { start: 0.42, end: 0.96, x: 18, dx: 6.2, y: 7, height: 10.8, radius: 1.55 },
    { start: 0.48, end: 0.91, x: 12, dx: -1.9, y: 6, height: 12.1, radius: 0.88 },
  ];

  return (
    <svg
      className="stalker-bottom-nav-icon"
      viewBox="0 0 24 24"
      width="24"
      height="24"
      aria-hidden="true"
      focusable="false"
      style={{ overflow: "visible" }}
      data-morph-progress={p.toFixed(3)}
    >
      <defs>
        <clipPath id={clipId}>
          <path d={silhouette} clipRule="evenodd" />
        </clipPath>
      </defs>
      <g transform={transform}>
        <path d={liquid} fill="var(--stalker-frog, #abcf11)" clipPath={`url(#${clipId})`} />
        <path
          data-icon-outline
          d={silhouette}
          fill="none"
          stroke="currentColor"
          strokeWidth={round3(outline)}
          strokeLinejoin="round"
        />
      </g>
      {droplets.map((drop, i) => {
        const t = phase(p, drop.start, drop.end);
        const arc = Math.sin(Math.PI * t);
        if (t === 0 || t === 1) return null;
        const radius = drop.radius * Math.pow(arc, 0.8);
        const cx = drop.x + drop.dx * t;
        const cy = drop.y - drop.height * arc + 1.2 * t;
        return (
          <ellipse
            key={i}
            data-liquid-droplet
            cx={round3(cx)}
            cy={round3(cy)}
            rx={round3(radius * (0.8 + 0.2 * arc))}
            ry={round3(radius * (1.25 - 0.25 * arc))}
            transform={`rotate(${round3(drop.dx * 5 * (1 - t))} ${round3(cx)} ${round3(cy)})`}
            opacity={round3(Math.min(1, 2.4 * arc))}
            fill="var(--stalker-frog, #abcf11)"
          />
        );
      })}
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
