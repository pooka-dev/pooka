import { createRoot } from "react-dom/client";
import "@/app/globals.css";
import { PhaseScreen } from "./screens";
import { createPhaseMock } from "./transport";

const mock = createPhaseMock();
window.fetch = mock.fetch;
const phase = new URLSearchParams(location.search).get("phase") === "2" ? 2 : 1;
createRoot(document.getElementById("root")!).render(<PhaseScreen mock={mock} phase={phase} />);
