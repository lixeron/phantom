import { useState, useEffect } from "react";
import { GetStatus, Doctor } from "../wailsjs/go/main/App";

function App() {
  const [status, setStatus] = useState<Record<string, any>>({});
  const [doctor, setDoctor] = useState<Record<string, any>>({});

  useEffect(() => {
    GetStatus().then(setStatus);
    Doctor().then(setDoctor);
  }, []);

  return (
    <div
      style={{
        padding: "24px",
        fontFamily: "monospace",
        color: "#ebdbb2",
        backgroundColor: "#1d2021",
        minHeight: "100vh",
      }}
    >
      <h1 style={{ color: "#fb4934", marginBottom: "8px" }}>👻 Phantom</h1>
      <p style={{ color: "#a89984", marginTop: 0 }}>Invisible AI Copilot</p>

      <h2 style={{ color: "#fabd2f", fontSize: "14px" }}>STATUS</h2>
      <pre style={{ color: "#b8bb26" }}>
        {JSON.stringify(status, null, 2)}
      </pre>

      <h2 style={{ color: "#fabd2f", fontSize: "14px" }}>DIAGNOSTICS</h2>
      <pre style={{ color: "#83a598" }}>
        {JSON.stringify(doctor, null, 2)}
      </pre>
    </div>
  );
}

export default App;