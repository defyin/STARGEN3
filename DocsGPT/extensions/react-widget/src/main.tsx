
//development
import { createRoot } from "react-dom/client";  // React DOM操作
import { App } from "./App";
import React from "react";  // React核心库
const container = document.getElementById("app") as HTMLElement;
const root = createRoot(container)
root.render(<App />);
