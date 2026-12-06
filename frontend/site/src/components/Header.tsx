import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router";

import { PAGES } from "../routes";

export function Header() {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const listId = useId();
  const { key, pathname } = useLocation();

  useEffect(() => setOpen(false), [key]); // also covers Back and Forward

  function closeOnEscape(event: KeyboardEvent) {
    if (event.key !== "Escape" || !open) return;
    setOpen(false);
    button.current?.focus(); // the link that had focus is about to be hidden
  }

  function choose(path: string) {
    setOpen(false);
    // Choosing the current page moves nowhere, so keep focus on something visible.
    if (open && path === pathname) button.current?.focus();
  }

  return (
    <header className="site-header" onKeyDown={closeOnEscape}>
      <span className="brand">Veridane Markets</span>
      <nav aria-label="Primary">
        <button
          ref={button}
          type="button"
          className="menu-button"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen(!open)}
        >
          Menu
        </button>
        <ul id={listId} className={open ? "nav-list is-open" : "nav-list"}>
          {PAGES.map(({ path, label, trackId }) => (
            <li key={path}>
              <NavLink
                to={path}
                end
                caseSensitive
                data-track-id={trackId}
                onClick={() => choose(path)}
              >
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}
