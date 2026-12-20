import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";
import { fileURLToPath } from "node:url";

export default defineConfig({
  plugins: [react(), tailwind()],
  server: {
    port: 5173,
    host: "127.0.0.1",
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/mock-external": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  build: {
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (
            id.includes("commonjsHelpers.js") ||
            /\/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler|react-compiler-runtime)\//.test(
              id,
            )
          ) {
            return "react-runtime";
          }
          if (id.includes("node_modules")) {
            if (/elevenlabs|livekit/.test(id)) return "elevenlabs";
            if (/recharts|d3-|victory|redux|immer|reselect/.test(id))
              return "charts";
            if (/radix-ui|@floating-ui|@hugeicons|@tanstack/.test(id))
              return "ui";
            if (/zod|react-hook-form/.test(id)) return "forms";
          }
        },
      },
    },
  },
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
});
