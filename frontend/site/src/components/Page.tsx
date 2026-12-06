import { type ReactNode, useEffect, useId } from "react";

/** The heading is where keyboard focus lands after moving to a new page. */
export function Page({ title, children }: { title: string; children: ReactNode }) {
  const headingId = useId();
  useEffect(() => {
    document.title = `${title} | Veridane Markets (fictional)`;
  }, [title]);
  return (
    <article aria-labelledby={headingId}>
      <h1 id={headingId} tabIndex={-1}>
        {title}
      </h1>
      {children}
    </article>
  );
}
