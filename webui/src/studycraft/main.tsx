import ReactDOM from "react-dom/client";
import StudyCraftApp from "./App";
import "../globals.css";
import "./studycraft.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
ReactDOM.createRoot(root).render(<StudyCraftApp />);
