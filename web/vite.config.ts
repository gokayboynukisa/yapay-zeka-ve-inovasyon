import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": api, "/plumes": api } },
  preview: { proxy: { "/api": api, "/plumes": api } },
  build: { chunkSizeWarningLimit: 1200 },
});
