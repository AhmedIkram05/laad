import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "url";
import path from "path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

/** Stub CSS imports during test — no empty files needed. */
function cssStubPlugin() {
  return {
    name: "css-stub",
    resolveId(id) {
      if (id.endsWith(".css")) return id;
    },
    load(id) {
      if (id.endsWith(".css")) return { code: "export default {}", map: null };
    },
  };
}

export default defineConfig({
  plugins: [react(), cssStubPlugin()],
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.js"],
    include: ["src/**/*.{test,spec}.{js,jsx}"],
    // Heavier per-file jsdom environments under parallel load on CI runners
    // push borderline waitFor tests past the 5s default.
    testTimeout: 15000,
    coverage: {
      provider: "v8",
      reporter: ["text", "text-summary", "lcov"],
      include: ["src/**"],
      exclude: [
        "src/test/**",
        "src/main.jsx",
      ],
      // Floor set just below the 2026-12 baseline (Stmts 97.49, Branch 90.9,
      // Funcs 97.61, Lines 98.81) so coverage cannot silently regress (FE-32).
      thresholds: {
        statements: 95,
        branches: 88,
        functions: 96,
        lines: 97,
      },
    },
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
});
