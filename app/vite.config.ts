import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { homedir } from "node:os";

// In dev, Vite serves the page, so inject the engine's session token ourselves.
function engineToken(): Plugin {
  return {
    name: "layercad-token",
    apply: "serve", // never in a build: that would ship this machine's token in the package
    transformIndexHtml(html) {
      try {
        const s = JSON.parse(readFileSync(`${homedir()}/.layercad/server.json`, "utf8"));
        return html.replace(
          "</head>",
          `<script>window.LAYERCAD_TOKEN=${JSON.stringify(s.token)};</script></head>`,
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
