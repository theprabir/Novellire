import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "@fontsource-variable/inter";
import "@fontsource-variable/source-serif-4";
import "./styles.css";

import { App } from "./App.tsx";

function mount(): void {
  const container = document.getElementById("root");
  if (!container) {
    throw new Error("The application root element is missing from index.html.");
  }
  createRoot(container).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

mount();

