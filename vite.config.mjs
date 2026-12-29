import { fileURLToPath } from "node:url";
import { studioSettingsPlugin } from "./sdk/standalone-settings-server.js";
import { defineConfig } from "vitest/config";

import { compareBridge } from "./dev/bridge.mjs";

export default defineConfig(({ mode }) => ({
  plugins: [studioSettingsPlugin("tools"), ...(mode === "native" ? [compareBridge()] : [])],
  // Prebundle both JSX runtimes before serving the first module graph.
  optimizeDeps: { include: ["react", "react-dom", "react-dom/client", "react/jsx-runtime", "react/jsx-dev-runtime"] },
  resolve: { alias: {
    "@zicode/studio-sdk/tools": fileURLToPath(new URL("./sdk/frontend/src/studio-tools", import.meta.url)),
    i18n: fileURLToPath(new URL("./sdk/public/i18n.js", import.meta.url)),
  } },
  server: { host: "127.0.0.1", cors: false, strictPort: true },
  build: { target: "es2022", sourcemap: true },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}", "dev/**/*.test.{ts,tsx}"],
    maxWorkers: 3, minWorkers: 1,
    poolOptions: { forks: { execArgv: Number(process.versions.node.split(".")[0]) >= 25 ? ["--no-experimental-webstorage"] : [] } },
  },
}));
