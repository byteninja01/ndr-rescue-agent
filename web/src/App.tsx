import { useState } from "react";
import { CustomerChat } from "./CustomerChat";
import { DemoPicker } from "./DemoPicker";
import { OpsConsole } from "./OpsConsole";

export function App() {
  const [path, setPath] = useState(() => window.location.pathname);

  const navigate = (next: string) => {
    window.history.pushState({}, "", next);
    setPath(next);
  };

  if (path.startsWith("/chat/")) {
    const token = path.slice("/chat/".length).split("/")[0];
    return <CustomerChat token={token} />;
  }

  if (path.startsWith("/demo")) {
    return (
      <div>
        <div className="topbar">
          <div className="topbar-brand">
            <span className="brand-mark">D</span>
            <span>Dellivery NDR Rescue</span>
            <span className="brand-sub">Demo</span>
          </div>
          <div className="topbar-nav">
            <button className="nav-btn nav-btn-outline" onClick={() => navigate("/ops")}>Ops Console</button>
          </div>
        </div>
        <DemoPicker onOpenChat={(tok) => navigate(`/chat/${tok}`)} />
      </div>
    );
  }

  return <OpsConsole onGoDemo={() => navigate("/demo")} />;
}
