import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

const KEY = "websig.sidebarWidth";
export const SIDEBAR_DEFAULT = 420;
const MIN = 320;
const MAP_MIN = 320; // always leave this much map visible
const STEP = 40;

const maxWidth = () => Math.max(MIN, window.innerWidth - MAP_MIN);
const clamp = (w: number) => Math.round(Math.min(Math.max(w, MIN), maxWidth()));
/** Width used by the double-click « large » position: enough for the inspector and result tables. */
const wide = () => clamp(window.innerWidth * 0.55);

/** Sidebar width, remembered between visits and kept inside the window when it is resized. */
export function useSidebarWidth() {
  const [width, setWidth] = useState(() => {
    const saved = Number(localStorage.getItem(KEY));
    return clamp(Number.isFinite(saved) && saved > 0 ? saved : SIDEBAR_DEFAULT);
  });
  useEffect(() => {
    const onResize = () => setWidth((w) => clamp(w));
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const set = useCallback((w: number) => {
    const next = clamp(w);
    setWidth(next);
    localStorage.setItem(KEY, String(next));
  }, []);
  return [width, set] as const;
}

/**
 * Vertical handle between the side panel and the map. Drag it, use ← / → (Home / End), or
 * double-click to switch between the normal and the large panel.
 */
export function SidebarResizer({ width, onWidth, onDone }: {
  width: number; onWidth: (w: number) => void; onDone?: () => void;
}) {
  const dragging = useRef(false);
  const [active, setActive] = useState(false);

  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragging.current = true;
    setActive(true);
    document.body.classList.add("is-resizing");
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (dragging.current) onWidth(e.clientX);
  };
  const up = (e: PointerEvent<HTMLDivElement>) => {
    if (!dragging.current) return;
    dragging.current = false;
    setActive(false);
    e.currentTarget.releasePointerCapture(e.pointerId);
    document.body.classList.remove("is-resizing");
    onDone?.();
  };
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    const next = e.key === "ArrowLeft" ? width - STEP : e.key === "ArrowRight" ? width + STEP
      : e.key === "Home" ? MIN : e.key === "End" ? maxWidth() : null;
    if (next === null) return;
    e.preventDefault();
    onWidth(next);
    onDone?.();
  };
  const toggle = () => {
    onWidth(width < wide() - STEP ? wide() : SIDEBAR_DEFAULT);
    onDone?.();
  };

  return (
    <div
      className={`sidebar-resizer ${active ? "sidebar-resizer--active" : ""}`}
      role="separator"
      aria-orientation="vertical"
      aria-label="Largeur du panneau latéral"
      aria-valuemin={MIN}
      aria-valuemax={maxWidth()}
      aria-valuenow={width}
      aria-valuetext={`${width} pixels`}
      tabIndex={0}
      title="Glisser pour élargir le panneau · double-clic : large / normal · flèches ← →"
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onDoubleClick={toggle}
      onKeyDown={key}
    >
      <span aria-hidden="true" />
    </div>
  );
}
