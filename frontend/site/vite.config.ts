import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

import { PUBLIC_PREFIX, secretGuard } from "./build/guards.ts";

// The API accepts events only from this exact address, so never use another port.
const address = { host: "127.0.0.1", port: 5174, strictPort: true, cors: false };

// The page may load its own files and talk to the local API. Nothing else.
const contentSecurityPolicy = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self'",
  "connect-src 'self' http://127.0.0.1:8000",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'none'",
].join("; ");

export default defineConfig({
  plugins: [react(), secretGuard()],
  envPrefix: PUBLIC_PREFIX, // VITE_ variables are never read
  envDir: false, // no .env file can put a secret into the built site
  server: address,
  preview: {
    ...address,
    headers: {
      "Content-Security-Policy": contentSecurityPolicy,
      "Referrer-Policy": "no-referrer",
      "X-Content-Type-Options": "nosniff",
    },
  },
  build: { assetsInlineLimit: 0, sourcemap: false },
  test: { environment: "node", include: ["tests/**/*.test.{ts,tsx}"] },
});
