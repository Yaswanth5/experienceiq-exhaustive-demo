import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { expect, test } from "vitest";

import packageFile from "../package.json";
import { App } from "../src/App";
import { DISCLAIMER, FICTION_NOTICE } from "../src/notices";
import config from "../vite.config";

test("the page shows both notices", () => {
  const html = renderToStaticMarkup(
    <MemoryRouter initialEntries={["/home"]}>
      <App />
    </MemoryRouter>,
  );
  expect(html).toContain(FICTION_NOTICE);
  expect(html).toContain(DISCLAIMER);
});

test("the notices keep their approved wording", () => {
  expect(FICTION_NOTICE).toBe("Fictional data — simulation only");
  expect(DISCLAIMER).toBe(
    "Independent educational demonstration. Not affiliated with any real company or organisation. All companies, figures and visits are fictional.",
  );
});

test.each(["server", "preview"] as const)("%s uses only the approved address", (mode) => {
  expect(config[mode]).toMatchObject({ host: "127.0.0.1", port: 5174, strictPort: true });
  expect(config[mode]).not.toHaveProperty("proxy");
});

test("the built page may contact only itself and the local API", () => {
  const headers = config.preview?.headers as Record<string, string>;
  const policy = headers["Content-Security-Policy"] ?? "";
  expect(policy).toContain("default-src 'none'");
  expect(policy).toContain("connect-src 'self' http://127.0.0.1:8000;");
  expect(policy).not.toMatch(/unsafe|\*|https:/);
});

test("environment files are never read into the site", () => {
  expect(config.envDir).toBe(false);
});

test("every package has an exact version", () => {
  const versions = Object.values({
    ...packageFile.dependencies,
    ...packageFile.devDependencies,
  });
  expect(versions.length).toBeGreaterThan(0);
  for (const version of versions) {
    expect(version).toMatch(/^\d+\.\d+\.\d+$/);
  }
});
