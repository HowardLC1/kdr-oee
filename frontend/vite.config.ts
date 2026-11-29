import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.OEE_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Allow the temporary public link from `cloudflared tunnel --url http://localhost:5173`.
    allowedHosts: [".trycloudflare.com"],
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
});
