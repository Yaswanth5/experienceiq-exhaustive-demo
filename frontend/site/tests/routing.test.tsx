import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, test } from "vitest";

import { App } from "../src/App";
import { DISCLAIMER, FICTION_NOTICE } from "../src/notices";
import { exactPath, PAGES } from "../src/routes";

const render = (path: string) =>
  renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

const currentLinks = (html: string) =>
  [...html.matchAll(/<a[^>]*aria-current="page"[^>]*>([^<]*)<\/a>/g)].map((match) => match[1]);

const PATHS = PAGES.map(({ path, label }) => [path, label] as const);
const UNKNOWN = ["/nothing", "/financials/AVL7", "/Home", "/search", "/home/x"];

test("the pages are exactly the agreed ones", () => {
  expect(PAGES.map(({ path }) => path)).toEqual(["/home", "/financials", "/support"]);
});

describe.each(PATHS)("%s", (path, label) => {
  test("shows its own heading", () => {
    expect(render(path)).toMatch(new RegExp(`<h1[^>]*>${label}</h1>`));
  });

  test("marks only its own link as current", () => {
    expect(currentLinks(render(path))).toEqual([label]);
  });

  test("keeps its link current when the address has a query", () => {
    expect(currentLinks(render(`${path}?a=1`))).toEqual([label]);
  });

  test("a trailing slash means the same page", () => {
    expect(exactPath(`${path}/`)).toBe(path);
    expect(exactPath(path)).toBeNull();
  });
});

describe.each(UNKNOWN)("unknown address %s", (path) => {
  test("shows the not-found page, with no current link", () => {
    const html = render(path);
    expect(html).toMatch(/<h1[^>]*>Page not found<\/h1>/);
    expect(currentLinks(html)).toEqual([]);
  });
});

test("the not-found page never repeats the address", () => {
  expect(render("/secret-words-in-address")).not.toContain("secret-words");
});

test.each([...PATHS.map(([path]) => path), "/nothing"])("%s has both notices and landmarks", (path) => {
  const html = render(path);
  expect(html).toContain(FICTION_NOTICE);
  expect(html).toContain(DISCLAIMER);
  for (const tag of ["<header", '<nav aria-label="Primary"', '<main id="main"', "<footer"]) {
    expect(html.split(tag)).toHaveLength(2); // exactly one
  }
  expect(html.match(/<h1/g)).toHaveLength(1);
});

test("the menu button is closed, labelled, and points to the list", () => {
  const html = render("/home");
  const id = /<button[^>]*aria-controls="([^"]+)"/.exec(html)?.[1];
  expect(html).toMatch(/<button[^>]*type="button"[^>]*aria-expanded="false"[^>]*>Menu<\/button>/);
  expect(html).toContain(`<ul id="${id}"`);
});
