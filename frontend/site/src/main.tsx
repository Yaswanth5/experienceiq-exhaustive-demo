import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import { App } from "./App";
import { startDemo } from "./behavior/demo";
import { startSwitch } from "./behavior/firstTabClick";
import { startTracker } from "./tracker";
import "./styles.css";

startSwitch();
startDemo();
startTracker(); // outside React, so it runs exactly once per page load

const root = document.getElementById("root");
if (root === null) {
  throw new Error("Page is missing its root element.");
}
createRoot(root).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
