import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { PATH_ROUTES } from "./src/routes";

export default defineConfig({
  base: process.env.VITE_BASE_PATH || "/",
  plugins: [
    react(),
    {
      name: "static-route-pages",
      enforce: "post",
      apply: "build",
      generateBundle(_, bundle) {
        // GitHub Pages otherwise serves deep links through 404.html with HTTP 404.
        const index = bundle["index.html"];
        if (index?.type !== "asset") this.error("Missing HTML entry page");
        for (const path of PATH_ROUTES.keys()) {
          if (path === "/") continue;
          this.emitFile({ type: "asset", fileName: path.slice(1) + "/index.html", source: index.source });
        }
      },
    },
  ],
  build: {
    outDir: "dist",
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks: {
          "react-vendor": ["react", "react-dom"],
          "lucide-icons": ["lucide-react"],
        },
      },
    },
  },
});
