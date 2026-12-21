import { createRoot } from "react-dom/client";
import { LazyMotion, MotionConfig, domAnimation } from "motion/react";
import "./style.css";
import { App } from "./App";
import "./workbench-polish.css";
import { applyPreferences, defaults } from "./prefs";
import { applyTheme } from "./theme";

applyTheme(null);
applyPreferences(defaults);
createRoot(document.getElementById("root")!).render(
  <MotionConfig reducedMotion="user">
    <LazyMotion features={domAnimation}>
      <App />
    </LazyMotion>
  </MotionConfig>,
);
