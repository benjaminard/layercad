import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { homedir } from "node:os";

// In dev, Vite serves the page, so inject the engine's session token ourselves.
function engineToken(): Plugin {
  return {
    name: "printwright-token",
    transformIndexHtml(html) {
      try {
        const s = JSON.parse(readFileSync(`${homedir()}/.printwright/server.json`, "utf8"));
        return html.replace(
          "</head>",
          `<script>window.PRINTWRIGHT_TOKEN=${JSON.stringify(s.token)};</script></head>`,
        );
      } catch {
        return html;
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), engineToken()],
  server: { port: 5173, proxy: { "/ws": { target: "ws://127.0.0.1:8765", ws: true } } },
});
