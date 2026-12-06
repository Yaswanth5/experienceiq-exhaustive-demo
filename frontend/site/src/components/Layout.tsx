import { useEffect, useRef } from "react";
import { Outlet, useLocation } from "react-router";

import { DISCLAIMER, FICTION_NOTICE } from "../notices";
import { pageShown } from "../tracker";
import { Header } from "./Header";

export function Layout() {
  const { pathname } = useLocation();
  const main = useRef<HTMLElement>(null);
  const lastPath = useRef(pathname);

  useEffect(() => {
    if (lastPath.current === pathname) return; // leave focus alone on first load
    lastPath.current = pathname;
    window.scrollTo(0, 0);
    main.current?.querySelector("h1")?.focus();
  }, [pathname]);

  useEffect(() => pageShown(pathname), [pathname]);

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to main content
      </a>
      <aside className="fiction-notice" aria-label="About this site">
        {FICTION_NOTICE}
      </aside>
      <Header />
      <main id="main" ref={main} tabIndex={-1}>
        <Outlet />
      </main>
      <footer>{DISCLAIMER}</footer>
    </>
  );
}
