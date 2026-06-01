import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: proxy REST + the WebSocket terminal path to the backend container.
// In prod the backend serves the built assets, so no proxy is needed.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
        ws: true,
      },
    },
  },
  build: {
    outDir: "dist",
  },
});
