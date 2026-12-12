import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { claimLinkFromUrl } from "./lib/api";
import "./index.css";

// A texted "see your cart" link (?link=...) signs this tab in as that iMessage user before the
// app loads its data, so the website shows the same cart, photo and looks.
void claimLinkFromUrl().finally(() => {
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
});
