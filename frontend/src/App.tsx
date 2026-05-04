import { useState, useEffect } from "react";
import { GetStatus } from "../wailsjs/go/main/App";
import { EventsOn } from "../wailsjs/runtime/runtime";

interface PhantomStatus {
  aiConnected: boolean;
  audioEnabled: boolean;
  screenEnabled: boolean;
  overlayVisible: boolean;
  activeProfile: string;
}

function App() {
  const [status, setStatus] = useState<PhantomStatus>({
    aiConnected: false,
    audioEnabled: false,
    screenEnabled: false,
    overlayVisible: true,
    activeProfile: "default",
  });
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    // Load initial status
    GetStatus().then((s: any) => setStatus(s));

    // Listen for real-time status updates from hotkeys
    EventsOn("statusUpdate", (newStatus: any) => {
      setStatus(newStatus);
    });
  }, []);

  // Enable window dragging
  const handleMouseDown = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest("[data-no-drag]")) return;
    setIsDragging(true);
    // @ts-ignore - Wails runtime drag
    (window as any).runtime?.WindowStartDrag?.();
  };

  return (
    <div
      style={{
        width: "100%",
        height: "100vh",
        background: "rgba(29, 32, 33, 0.85)",
        borderRadius: "12px",
        border: "1px solid rgba(251, 73, 52, 0.3)",
        fontFamily: "'JetBrains Mono', 'Cascadia Code', 'Fira Code', monospace",
        color: "#ebdbb2",
        display: "flex",
        flexDirection: "column",
        overflow: "hidden",
        cursor: isDragging ? "grabbing" : "default",
        userSelect: "none",
      }}
      onMouseDown={handleMouseDown}
      onMouseUp={() => setIsDragging(false)}
    >
      {/* Title Bar */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "12px 16px",
          borderBottom: "1px solid rgba(168, 153, 132, 0.2)",
          cursor: "grab",
        }}
        // @ts-ignore
        onMouseDown={() => (window as any).runtime?.WindowStartDrag?.()}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <span style={{ fontSize: "18px" }}>👻</span>
          <span
            style={{
              fontSize: "14px",
              fontWeight: 700,
              color: "#fb4934",
              letterSpacing: "2px",
              textTransform: "uppercase",
            }}
          >
            Phantom
          </span>
        </div>
        <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
          <StatusDot active={status.aiConnected} label="AI" />
          <StatusDot active={status.audioEnabled} label="MIC" color="#fabd2f" />
          <StatusDot active={status.screenEnabled} label="VIS" color="#83a598" />
        </div>
      </div>

      {/* Mode Indicators */}
      <div
        style={{
          padding: "8px 16px",
          display: "flex",
          gap: "8px",
          flexWrap: "wrap",
          borderBottom: "1px solid rgba(168, 153, 132, 0.1)",
        }}
      >
        <ModeBadge
          label={status.audioEnabled ? "🎤 LISTENING" : "🔇 MUTED"}
          active={status.audioEnabled}
        />
        <ModeBadge
          label={status.screenEnabled ? "👁 VISION ON" : "👁 VISION OFF"}
          active={status.screenEnabled}
        />
        <ModeBadge
          label={`PROFILE: ${status.activeProfile.toUpperCase()}`}
          active={true}
          color="#d3869b"
        />
      </div>

      {/* Suggestions Area */}
      <div
        style={{
          flex: 1,
          padding: "16px",
          display: "flex",
          flexDirection: "column",
          gap: "12px",
          overflowY: "auto",
        }}
      >
        <div
          style={{
            fontSize: "10px",
            color: "#665c54",
            textTransform: "uppercase",
            letterSpacing: "1px",
          }}
        >
          Suggestions
        </div>

        {/* Placeholder - will be populated by AI suggestions */}
        <div
          style={{
            padding: "16px",
            background: "rgba(60, 56, 54, 0.5)",
            borderRadius: "8px",
            borderLeft: "3px solid #504945",
            color: "#928374",
            fontSize: "13px",
            lineHeight: "1.5",
          }}
        >
          Waiting for conversation...
          <br />
          <span style={{ fontSize: "11px", color: "#665c54" }}>
            AI suggestions will appear here during calls
          </span>
        </div>
      </div>

      {/* Status Bar */}
      <div
        style={{
          padding: "8px 16px",
          borderTop: "1px solid rgba(168, 153, 132, 0.2)",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          fontSize: "10px",
          color: "#665c54",
        }}
      >
        <span>
          {status.aiConnected ? "✓ AI connected" : "✗ AI disconnected"}
        </span>
        <span>Ctrl+Shift+H to hide • Ctrl+Shift+Q panic</span>
      </div>
    </div>
  );
}

// --- Sub-components ---

function StatusDot({
  active,
  label,
  color = "#b8bb26",
}: {
  active: boolean;
  label: string;
  color?: string;
}) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: "4px",
        fontSize: "10px",
        color: active ? color : "#504945",
      }}
    >
      <div
        style={{
          width: "6px",
          height: "6px",
          borderRadius: "50%",
          background: active ? color : "#504945",
          boxShadow: active ? `0 0 6px ${color}` : "none",
        }}
      />
      {label}
    </div>
  );
}

function ModeBadge({
  label,
  active,
  color = "#b8bb26",
}: {
  label: string;
  active: boolean;
  color?: string;
}) {
  return (
    <div
      style={{
        padding: "4px 10px",
        borderRadius: "4px",
        fontSize: "11px",
        fontWeight: 600,
        background: active ? `${color}15` : "rgba(80, 73, 69, 0.3)",
        color: active ? color : "#665c54",
        border: `1px solid ${active ? `${color}30` : "transparent"}`,
      }}
    >
      {label}
    </div>
  );
}

export default App;
