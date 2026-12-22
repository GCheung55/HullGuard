import "./styles/globals.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

const rootEl = document.getElementById("root");
if (rootEl) {
  createRoot(rootEl).render(
    <StrictMode>
      <main className="p-4 text-sm text-foreground bg-background">
        HullGuard Config UI scaffold
      </main>
    </StrictMode>,
  );
}
