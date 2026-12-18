import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
export default defineConfig({
  base: "./",
  plugins: [tailwind()],
  build: {
    target: "es2020",
    assetsDir: "assets",
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 1100,
  },
});
