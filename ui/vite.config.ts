import fs from "node:fs";
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import browserslist from "browserslist";
import { browserslistToTargets } from "lightningcss";
import { viteSingleFile } from "vite-plugin-singlefile";
import { type Plugin, defineConfig } from "vitest/config";

function emitLfConfigHtml(): Plugin {
  return {
    name: "hullguard-emit-lf-config-html",
    closeBundle() {
      const distDir = path.resolve(import.meta.dirname, "dist");
      const srcPath = path.join(distDir, "index.html");
      if (!fs.existsSync(srcPath)) {
        return;
      }
      const html = fs.readFileSync(srcPath, "utf8").replace(/\r\n/g, "\n");
      const outPath = path.resolve(
        import.meta.dirname,
        "..",
        "src",
        "hullguard",
        "assets",
        "config_ui.html",
      );
      fs.mkdirSync(path.dirname(outPath), { recursive: true });
      fs.writeFileSync(outPath, html, "utf8");
    },
  };
}

export default defineConfig({
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "src"),
    },
  },
  plugins: [react(), tailwindcss(), viteSingleFile(), emitLfConfigHtml()],
  css: {
    transformer: "lightningcss",
    lightningcss: {
      targets: browserslistToTargets(browserslist(["chrome >= 111", "safari >= 16.4"])),
    },
  },
  build: {
    sourcemap: false,
    cssCodeSplit: false,
    assetsInlineLimit: 100_000_000,
  },
  test: {
    environment: "node",
    coverage: {
      provider: "v8",
      reporter: ["text", "lcov"],
      reportsDirectory: "coverage",
      include: ["src/lib/**/*.ts"],
      exclude: ["src/__tests__/**"],
    },
  },
});
