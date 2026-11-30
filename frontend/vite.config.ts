import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.OEE_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: { groups: [{ name: "chart-renderer", test: /[\/]node_modules[\/]zrender[\/]/ }] },
      },
    },
  },
  server: {
    port: 5173,
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
});
