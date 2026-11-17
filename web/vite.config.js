// Vite settings for the simulator tab.
// - base "/app/": the backend serves the built files at /app/.
// - The dev server sends /api calls to the local backend (127.0.0.1 only).
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const backendPort = process.env.SIM_BACKEND_PORT || "8765";

export default defineConfig({
  base: "/app/",
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": { target: "http://127.0.0.1:" + backendPort, changeOrigin: false },
    },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
