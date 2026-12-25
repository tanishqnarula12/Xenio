import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { lendVoice } from "./app";
import { CloudPage } from "./CloudPage";
import "../styles/tokens.css";
import "../styles/base.css";
import "../styles/app.css";
import "../styles/phone.css";
import "../styles/cloud.css";
import "../styles/plan.css";

lendVoice();
document.documentElement.classList.add("phone");
createRoot(document.getElementById("root")!).render(<StrictMode><CloudPage /></StrictMode>);
