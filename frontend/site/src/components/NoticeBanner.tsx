import { useEffect, useRef, useState } from "react";

import { improved } from "../behavior/demo";
import { covered } from "../tracker";

/** A notice about figure updates, shown only when a test switches it on (a planted stressor).
 *
 * Release 1.0 places it in a fixed layer whose clear upper part lies over the page, so on a
 * phone it silently catches taps meant for the "View financial statements" button. The approved
 * fix places it in the page flow, with a dismiss button.
 */
export function NoticeBanner({ target }: { target: string }) {
  const layer = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(true);
  const inFlow = improved("notice_in_flow");

  useEffect(() => {
    if (inFlow || !open) return;
    const timer = setTimeout(() => {
      const cover = layer.current?.getBoundingClientRect();
      const under = document.querySelector(`[data-track-id="${target}"]`)?.getBoundingClientRect();
      if (!cover || !under || under.width === 0 || under.height === 0) return;
      const width = Math.max(0, Math.min(cover.right, under.right) - Math.max(cover.left, under.left));
      const height = Math.max(0, Math.min(cover.bottom, under.bottom) - Math.max(cover.top, under.top));
      const ratio = (width * height) / (under.width * under.height);
      if (ratio > 0) covered("notice.banner", target, ratio);
    }, 300);
    return () => clearTimeout(timer);
  }, [inFlow, open, target]);

  if (!open) return null;
  if (inFlow) {
    return (
      <div className="notice notice-in-flow" role="note">
        <p>
          <strong>Figures updated.</strong> Quarterly statements now include the latest quarter.
        </p>
        <button type="button" aria-label="Dismiss the figures notice" onClick={() => setOpen(false)}>
          Dismiss
        </button>
      </div>
    );
  }
  return (
    <div className="notice-layer" ref={layer} data-track-id="notice.banner">
      <div className="notice" role="note">
        <p>
          <strong>Figures updated.</strong> Quarterly statements now include the latest quarter.
        </p>
      </div>
    </div>
  );
}
