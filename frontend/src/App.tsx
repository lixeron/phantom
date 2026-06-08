import { useState, useEffect, useRef } from "react";
import {
  GetStatus, GetProfiles, StartInterview, SubmitInterview,
  RequestSuggestion, SwitchProfile,
} from "../wailsjs/go/main/App";
import { EventsOn } from "../wailsjs/runtime/runtime";

// --- Types ---

interface PhantomStatus {
  aiConnected: boolean;
  audioEnabled: boolean;
  screenEnabled: boolean;
  overlayVisible: boolean;
  activeProfile: string;
}

interface TranscriptEntry {
  speaker: string;
  text: string;
  timestamp: number;
}

interface Suggestion {
  text: string;
  index: number;
}

interface InterviewQuestion {
  id: string;
  category: string;
  question: string;
  examples: string;
}

type View = "hud" | "interview" | "profiles";

// --- Main App ---

function App() {
  const [view, setView] = useState<View>("hud");
  const [status, setStatus] = useState<PhantomStatus>({
    aiConnected: false,
    audioEnabled: false,
    screenEnabled: false,
    overlayVisible: true,
    activeProfile: "default",
  });
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);

  // Suggestion state
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [suggestionIdx, setSuggestionIdx] = useState(0);
  const [suggestionsLoading, setSuggestionsLoading] = useState(false);
  const [suggestionError, setSuggestionError] = useState<string | null>(null);
  const suggestionsRef = useRef<Suggestion[]>([]);
  suggestionsRef.current = suggestions;

  // Profile state
  const [profiles, setProfiles] = useState<string[]>([]);

  // Interview state
  const [questions, setQuestions] = useState<InterviewQuestion[]>([]);
  const [currentQ, setCurrentQ] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [profileName, setProfileName] = useState("");
  const [interviewDone, setInterviewDone] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    GetStatus().then((s: any) => setStatus(s));
    GetProfiles().then((p: string[]) => setProfiles(p || []));

    EventsOn("statusUpdate", (newStatus: any) => {
      setStatus(newStatus);
      // Refresh profiles list whenever status changes (new profile may have been saved)
      GetProfiles().then((p: string[]) => setProfiles(p || []));
    });

    EventsOn("transcript", (data: string) => {
      try {
        const entry = JSON.parse(data);
        setTranscript((prev) =>
          [...prev, { speaker: entry.speaker, text: entry.text, timestamp: entry.timestamp }].slice(-50)
        );
      } catch (e) { console.error("Failed to parse transcript:", e); }
    });

    EventsOn("suggestion", (data: string) => {
      try {
        const result = JSON.parse(data);
        setSuggestionsLoading(false);
        if (result.error) {
          setSuggestionError(result.error);
          setSuggestions([]);
        } else {
          setSuggestions(result.suggestions || []);
          setSuggestionIdx(0);
          setSuggestionError(null);
        }
      } catch (e) { console.error("Failed to parse suggestion:", e); }
    });

    EventsOn("suggestionLoading", () => {
      setSuggestionsLoading(true);
      setSuggestionError(null);
    });

    // Ctrl+Shift+Space — cycle to next suggestion, or request one if none
    EventsOn("nextSuggestion", () => {
      if (suggestionsRef.current.length > 0) {
        setSuggestionIdx((prev) => (prev + 1) % suggestionsRef.current.length);
      } else {
        setSuggestionsLoading(true);
        RequestSuggestion(false);
      }
    });

    // Ctrl+Shift+R — request fresh suggestions
    EventsOn("rephraseSuggestion", () => {
      setSuggestionsLoading(true);
      setSuggestionError(null);
      RequestSuggestion(true);
    });

    EventsOn("interviewQuestions", (data: string) => {
      try {
        const parsed = JSON.parse(data);
        setQuestions(parsed.questions || []);
        setCurrentQ(0);
        setAnswers({});
        setInterviewDone(false);
        setSaving(false);
      } catch (e) { console.error("Failed to parse questions:", e); }
    });

    EventsOn("interviewComplete", (data: string) => {
      try {
        const result = JSON.parse(data);
        if (result.success) {
          setInterviewDone(true);
          setSaving(false);
        }
      } catch (e) { console.error(e); }
    });

    EventsOn("panic", () => setTranscript([]));
  }, []);

  return (
    <div style={{
      width: "100%", height: "100vh",
      background: "rgba(29, 32, 33, 0.85)",
      borderRadius: "12px",
      border: "1px solid rgba(251, 73, 52, 0.3)",
      fontFamily: "'JetBrains Mono', 'Cascadia Code', 'Fira Code', monospace",
      color: "#ebdbb2",
      display: "flex", flexDirection: "column", overflow: "hidden",
      userSelect: "none",
    }}>
      {/* Title Bar */}
      <div
        style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          padding: "12px 16px",
          borderBottom: "1px solid rgba(168, 153, 132, 0.2)",
          cursor: "grab",
        }}
        onMouseDown={() => (window as any).runtime?.WindowStartDrag?.()}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <span style={{ fontSize: "18px" }}>👻</span>
          <span style={{ fontSize: "14px", fontWeight: 700, color: "#fb4934", letterSpacing: "2px", textTransform: "uppercase" }}>
            Phantom
          </span>
        </div>
        <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
          <NavButton label="HUD" active={view === "hud"} onClick={() => setView("hud")} />
          <NavButton label="TRAIN" active={view === "interview"} onClick={() => setView("interview")} />
          <NavButton label="PROFILES" active={view === "profiles"} onClick={() => setView("profiles")} />
          <StatusDot active={status.aiConnected} label="AI" />
        </div>
      </div>

      {/* View Router */}
      {view === "hud" && (
        <HUDView
          status={status}
          transcript={transcript}
          suggestions={suggestions}
          suggestionIdx={suggestionIdx}
          setSuggestionIdx={setSuggestionIdx}
          suggestionsLoading={suggestionsLoading}
          suggestionError={suggestionError}
          setSuggestionsLoading={setSuggestionsLoading}
          setSuggestionError={setSuggestionError}
        />
      )}
      {view === "interview" && (
        <InterviewView
          questions={questions}
          currentQ={currentQ}
          setCurrentQ={setCurrentQ}
          answers={answers}
          setAnswers={setAnswers}
          profileName={profileName}
          setProfileName={setProfileName}
          interviewDone={interviewDone}
          saving={saving}
          setSaving={setSaving}
          aiConnected={status.aiConnected}
          onComplete={() => setView("hud")}
        />
      )}
      {view === "profiles" && (
        <ProfilesView
          profiles={profiles}
          activeProfile={status.activeProfile}
          onSwitch={(name) => {
            SwitchProfile(name);
            setView("hud");
          }}
          onTrain={() => setView("interview")}
        />
      )}

      {/* Status Bar */}
      <div style={{
        padding: "8px 16px",
        borderTop: "1px solid rgba(168, 153, 132, 0.2)",
        display: "flex", justifyContent: "space-between", alignItems: "center",
        fontSize: "10px", color: "#665c54",
      }}>
        <span>{status.aiConnected ? "✓ AI connected" : "✗ AI disconnected"}</span>
        <span>⌃⇧Space next • ⌃⇧R rephrase • ⌃⇧H hide • ⌃⇧Q panic</span>
      </div>
    </div>
  );
}

// --- HUD View ---

function HUDView({
  status, transcript, suggestions, suggestionIdx, setSuggestionIdx,
  suggestionsLoading, suggestionError, setSuggestionsLoading, setSuggestionError,
}: {
  status: PhantomStatus;
  transcript: TranscriptEntry[];
  suggestions: Suggestion[];
  suggestionIdx: number;
  setSuggestionIdx: (n: number) => void;
  suggestionsLoading: boolean;
  suggestionError: string | null;
  setSuggestionsLoading: (b: boolean) => void;
  setSuggestionError: (s: string | null) => void;
}) {
  const transcriptEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [transcript]);

  const handleRequestSuggestion = (rephrase: boolean) => {
    setSuggestionsLoading(true);
    setSuggestionError(null);
    RequestSuggestion(rephrase);
  };

  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden" }}>
      {/* Mode Indicators */}
      <div style={{ padding: "8px 16px", display: "flex", gap: "8px", flexWrap: "wrap", borderBottom: "1px solid rgba(168, 153, 132, 0.1)" }}>
        <ModeBadge label={status.audioEnabled ? "🎤 LISTENING" : "🔇 MUTED"} active={status.audioEnabled} />
        <ModeBadge label={status.screenEnabled ? "👁 VISION ON" : "👁 VISION OFF"} active={status.screenEnabled} />
        <ModeBadge label={`PROFILE: ${status.activeProfile.toUpperCase()}`} active={true} color="#d3869b" />
      </div>

      {/* Suggestions Panel */}
      <SuggestionPanel
        suggestions={suggestions}
        currentIdx={suggestionIdx}
        onSetIdx={setSuggestionIdx}
        loading={suggestionsLoading}
        error={suggestionError}
        aiConnected={status.aiConnected}
        onRequest={() => handleRequestSuggestion(false)}
        onRephrase={() => handleRequestSuggestion(true)}
      />

      {/* Transcript */}
      <div data-no-drag style={{ flex: 1, padding: "12px 16px", overflowY: "auto", display: "flex", flexDirection: "column", gap: "6px" }}>
        <div style={{
          fontSize: "10px", color: "#665c54", textTransform: "uppercase", letterSpacing: "1px",
          marginBottom: "4px", position: "sticky", top: 0, background: "rgba(29, 32, 33, 0.95)", padding: "4px 0", zIndex: 1,
        }}>
          Live Transcript {transcript.length > 0 && <span style={{ color: "#504945" }}>({transcript.length})</span>}
        </div>
        {transcript.length === 0 ? (
          <div style={{ color: "#504945", fontSize: "12px", fontStyle: "italic" }}>
            {status.audioEnabled ? "Listening... speak or play audio" : "Press Ctrl+Shift+M to start listening"}
          </div>
        ) : (
          transcript.map((entry, i) => <TranscriptLine key={i} entry={entry} />)
        )}
        <div ref={transcriptEndRef} />
      </div>
    </div>
  );
}

// --- Suggestion Panel ---

function SuggestionPanel({
  suggestions, currentIdx, onSetIdx, loading, error,
  aiConnected, onRequest, onRephrase,
}: {
  suggestions: Suggestion[];
  currentIdx: number;
  onSetIdx: (n: number) => void;
  loading: boolean;
  error: string | null;
  aiConnected: boolean;
  onRequest: () => void;
  onRephrase: () => void;
}) {
  const hasSuggestions = suggestions.length > 0;
  const current = hasSuggestions ? suggestions[currentIdx] : null;
  const count = suggestions.length;

  return (
    <div style={{ padding: "12px 16px", borderBottom: "1px solid rgba(168, 153, 132, 0.1)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" }}>
        <SectionLabel>Suggestions</SectionLabel>
        <div style={{ display: "flex", gap: "6px" }}>
          {hasSuggestions && (
            <>
              <span style={{ fontSize: "10px", color: "#665c54", alignSelf: "center" }}>
                {currentIdx + 1}/{count}
              </span>
              <IconButton
                onClick={() => onSetIdx((currentIdx - 1 + count) % count)}
                title="Previous (↑)"
                disabled={loading}
              >←</IconButton>
              <IconButton
                onClick={() => onSetIdx((currentIdx + 1) % count)}
                title="Next (Ctrl+Shift+Space)"
                disabled={loading}
              >→</IconButton>
              <IconButton
                onClick={onRephrase}
                title="Rephrase (Ctrl+Shift+R)"
                disabled={loading || !aiConnected}
              >↺</IconButton>
            </>
          )}
          {!loading && (
            <button
              data-no-drag
              onClick={onRequest}
              disabled={!aiConnected}
              title={hasSuggestions ? "Regenerate suggestions" : "Get suggestions"}
              style={{
                padding: "3px 10px", borderRadius: "3px", border: "none",
                background: aiConnected ? "rgba(251, 73, 52, 0.15)" : "rgba(80, 73, 69, 0.3)",
                color: aiConnected ? "#fb4934" : "#504945",
                fontSize: "10px", fontWeight: 700, fontFamily: "inherit",
                cursor: aiConnected ? "pointer" : "not-allowed",
                textTransform: "uppercase", letterSpacing: "1px",
              }}
            >
              {hasSuggestions ? "↺ Redo" : "✦ Suggest"}
            </button>
          )}
        </div>
      </div>

      <div style={{
        padding: "12px",
        background: "rgba(60, 56, 54, 0.5)",
        borderRadius: "8px",
        borderLeft: `3px solid ${loading ? "#d79921" : hasSuggestions ? "#fb4934" : "#504945"}`,
        minHeight: "52px",
        display: "flex",
        alignItems: loading ? "center" : "flex-start",
      }}>
        {loading ? (
          <div style={{ display: "flex", alignItems: "center", gap: "8px", color: "#d79921", fontSize: "12px" }}>
            <Spinner />
            Generating suggestions...
          </div>
        ) : error ? (
          <div style={{ color: "#cc241d", fontSize: "12px", lineHeight: "1.5" }}>
            ⚠ {error}
          </div>
        ) : current ? (
          <div style={{ color: "#ebdbb2", fontSize: "13px", lineHeight: "1.6", fontStyle: "normal" }}>
            {current.text}
          </div>
        ) : (
          <div style={{ color: "#504945", fontSize: "12px", fontStyle: "italic" }}>
            {aiConnected
              ? "Click ✦ Suggest or press Ctrl+Shift+Space"
              : "AI not connected — start the Python service"}
          </div>
        )}
      </div>
    </div>
  );
}

// --- Profiles View ---

function ProfilesView({
  profiles, activeProfile, onSwitch, onTrain,
}: {
  profiles: string[];
  activeProfile: string;
  onSwitch: (name: string) => void;
  onTrain: () => void;
}) {
  return (
    <div data-no-drag style={{ flex: 1, padding: "16px", display: "flex", flexDirection: "column", gap: "12px", overflowY: "auto" }}>
      <div style={{ fontSize: "14px", color: "#fb4934", fontWeight: 700 }}>Personality Profiles</div>
      <div style={{ color: "#665c54", fontSize: "12px" }}>
        Active profile shapes how suggestions sound. Switch to change your tone.
      </div>

      {profiles.length === 0 ? (
        <div style={{ color: "#504945", fontSize: "12px", fontStyle: "italic" }}>No profiles yet — train one first.</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
          {profiles.map((name) => (
            <button
              key={name}
              onClick={() => name !== activeProfile && onSwitch(name)}
              style={{
                padding: "10px 14px", borderRadius: "6px",
                border: `1px solid ${name === activeProfile ? "rgba(251, 73, 52, 0.4)" : "#3c3836"}`,
                background: name === activeProfile ? "rgba(251, 73, 52, 0.08)" : "rgba(60, 56, 54, 0.4)",
                color: name === activeProfile ? "#fb4934" : "#ebdbb2",
                fontSize: "13px", fontFamily: "inherit", textAlign: "left",
                cursor: name === activeProfile ? "default" : "pointer",
                display: "flex", justifyContent: "space-between", alignItems: "center",
              }}
            >
              <span>{name}</span>
              {name === activeProfile && (
                <span style={{ fontSize: "10px", color: "#fb4934", textTransform: "uppercase", letterSpacing: "1px" }}>active</span>
              )}
            </button>
          ))}
        </div>
      )}

      <button
        onClick={onTrain}
        style={{
          marginTop: "8px", padding: "10px 16px", borderRadius: "6px", border: "none",
          background: "#fb4934", color: "#1d2021",
          fontSize: "12px", fontWeight: 700, fontFamily: "inherit",
          cursor: "pointer", textTransform: "uppercase", letterSpacing: "1px",
        }}
      >
        + Train New Profile
      </button>
    </div>
  );
}

// --- Interview View ---

function InterviewView({
  questions, currentQ, setCurrentQ, answers, setAnswers,
  profileName, setProfileName, interviewDone, saving, setSaving,
  aiConnected, onComplete,
}: {
  questions: InterviewQuestion[];
  currentQ: number;
  setCurrentQ: (n: number) => void;
  answers: Record<string, string>;
  setAnswers: (a: Record<string, string>) => void;
  profileName: string;
  setProfileName: (s: string) => void;
  interviewDone: boolean;
  saving: boolean;
  setSaving: (b: boolean) => void;
  aiConnected: boolean;
  onComplete: () => void;
}) {
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [inputValue, setInputValue] = useState("");

  useEffect(() => {
    if (questions.length > 0 && !interviewDone) {
      inputRef.current?.focus();
    }
  }, [currentQ, questions, interviewDone]);

  if (questions.length === 0) {
    return (
      <div data-no-drag style={{ flex: 1, padding: "24px 16px", display: "flex", flexDirection: "column", gap: "16px", overflowY: "auto" }}>
        <div style={{ fontSize: "16px", color: "#fb4934", fontWeight: 700 }}>Personality Training</div>
        <div style={{ color: "#a89984", fontSize: "13px", lineHeight: "1.6" }}>
          I'm going to ask you 16 questions to learn how you talk.
          Answer the way you'd actually text a friend — don't clean it up.
        </div>
        <div style={{ color: "#a89984", fontSize: "13px", lineHeight: "1.6" }}>
          Name this profile. You can have multiple — "casual" for friends, "professional" for work.
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
          <label style={{ fontSize: "11px", color: "#665c54", textTransform: "uppercase", letterSpacing: "1px" }}>
            Profile Name
          </label>
          <input
            type="text"
            value={profileName}
            onChange={(e) => setProfileName(e.target.value)}
            placeholder="e.g., casual, professional, interview"
            onKeyDown={(e) => {
              if (e.key === "Enter" && profileName.trim() && aiConnected) StartInterview();
            }}
            style={{
              background: "rgba(60, 56, 54, 0.8)", border: "1px solid #504945",
              borderRadius: "6px", padding: "10px 12px", color: "#ebdbb2",
              fontSize: "14px", fontFamily: "inherit", outline: "none",
            }}
          />
        </div>

        <button
          onClick={() => { if (profileName.trim() && aiConnected) StartInterview(); }}
          disabled={!profileName.trim() || !aiConnected}
          style={{
            padding: "12px 20px", borderRadius: "6px", border: "none",
            background: profileName.trim() && aiConnected ? "#fb4934" : "#504945",
            color: profileName.trim() && aiConnected ? "#1d2021" : "#665c54",
            fontSize: "13px", fontWeight: 700, fontFamily: "inherit",
            cursor: profileName.trim() && aiConnected ? "pointer" : "not-allowed",
            textTransform: "uppercase", letterSpacing: "1px",
          }}
        >
          {!aiConnected ? "AI not connected" : "Begin Interview"}
        </button>
      </div>
    );
  }

  if (interviewDone) {
    return (
      <div data-no-drag style={{ flex: 1, padding: "24px 16px", display: "flex", flexDirection: "column", gap: "16px", alignItems: "center", justifyContent: "center" }}>
        <div style={{ fontSize: "48px" }}>👻</div>
        <div style={{ fontSize: "16px", color: "#b8bb26", fontWeight: 700, textAlign: "center" }}>
          Profile "{profileName}" created
        </div>
        <div style={{ color: "#a89984", fontSize: "13px", textAlign: "center", lineHeight: "1.6" }}>
          I've learned your speech patterns. When I generate suggestions during calls, they'll sound like you — not like an AI.
        </div>
        <button
          onClick={onComplete}
          style={{
            padding: "12px 24px", borderRadius: "6px", border: "none",
            background: "#fb4934", color: "#1d2021",
            fontSize: "13px", fontWeight: 700, fontFamily: "inherit",
            cursor: "pointer", textTransform: "uppercase", letterSpacing: "1px",
          }}
        >
          Back to HUD
        </button>
      </div>
    );
  }

  const q = questions[currentQ];
  const progress = ((currentQ + 1) / questions.length) * 100;
  const isLast = currentQ === questions.length - 1;

  const submitAnswer = () => {
    if (!inputValue.trim()) return;
    const newAnswers = { ...answers, [q.id]: inputValue.trim() };
    setAnswers(newAnswers);
    setInputValue("");

    if (isLast) {
      setSaving(true);
      SubmitInterview(profileName, newAnswers);
    } else {
      setCurrentQ(currentQ + 1);
    }
  };

  return (
    <div data-no-drag style={{ flex: 1, padding: "16px", display: "flex", flexDirection: "column", gap: "12px", overflow: "hidden" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
        <div style={{ flex: 1, height: "3px", background: "#3c3836", borderRadius: "2px", overflow: "hidden" }}>
          <div style={{ width: `${progress}%`, height: "100%", background: "#fb4934", transition: "width 0.3s ease" }} />
        </div>
        <span style={{ fontSize: "11px", color: "#665c54", flexShrink: 0 }}>
          {currentQ + 1}/{questions.length}
        </span>
      </div>

      <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
        <span style={{
          fontSize: "10px", textTransform: "uppercase", letterSpacing: "1px",
          padding: "3px 8px", borderRadius: "3px",
          background: "rgba(251, 73, 52, 0.1)", color: "#fb4934",
        }}>
          {q.category}
        </span>
        <span style={{ fontSize: "10px", color: "#504945" }}>Training: {profileName}</span>
      </div>

      <div style={{ fontSize: "15px", color: "#ebdbb2", lineHeight: "1.5", fontWeight: 600 }}>{q.question}</div>
      <div style={{ fontSize: "12px", color: "#665c54", fontStyle: "italic" }}>{q.examples}</div>

      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: "8px" }}>
        <textarea
          ref={inputRef}
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submitAnswer(); }
          }}
          placeholder="Type your answer naturally..."
          style={{
            flex: 1, background: "rgba(60, 56, 54, 0.6)", border: "1px solid #504945",
            borderRadius: "8px", padding: "12px", color: "#ebdbb2",
            fontSize: "14px", fontFamily: "inherit", outline: "none",
            resize: "none", lineHeight: "1.5",
          }}
        />

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <button
            onClick={() => { if (currentQ > 0) setCurrentQ(currentQ - 1); }}
            disabled={currentQ === 0}
            style={{
              padding: "8px 16px", borderRadius: "4px", border: "1px solid #504945",
              background: "transparent", color: currentQ > 0 ? "#a89984" : "#3c3836",
              fontSize: "12px", fontFamily: "inherit", cursor: currentQ > 0 ? "pointer" : "default",
            }}
          >
            ← Back
          </button>

          <span style={{ fontSize: "11px", color: "#504945" }}>
            Enter to {isLast ? "finish" : "continue"} • Shift+Enter for newline
          </span>

          <button
            onClick={submitAnswer}
            disabled={!inputValue.trim() || saving}
            style={{
              padding: "8px 20px", borderRadius: "4px", border: "none",
              background: inputValue.trim() && !saving ? (isLast ? "#b8bb26" : "#fb4934") : "#504945",
              color: inputValue.trim() && !saving ? "#1d2021" : "#665c54",
              fontSize: "12px", fontWeight: 700, fontFamily: "inherit",
              cursor: inputValue.trim() && !saving ? "pointer" : "not-allowed",
            }}
          >
            {saving ? "Saving..." : isLast ? "Finish ✓" : "Next →"}
          </button>
        </div>
      </div>
    </div>
  );
}

// --- Shared Components ---

function NavButton({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      data-no-drag
      onClick={onClick}
      style={{
        padding: "3px 8px", borderRadius: "3px", border: "none",
        background: active ? "rgba(251, 73, 52, 0.2)" : "transparent",
        color: active ? "#fb4934" : "#665c54",
        fontSize: "10px", fontWeight: 700, fontFamily: "inherit",
        cursor: "pointer", textTransform: "uppercase", letterSpacing: "1px",
      }}
    >
      {label}
    </button>
  );
}

function IconButton({
  children, onClick, title, disabled,
}: {
  children: React.ReactNode;
  onClick: () => void;
  title?: string;
  disabled?: boolean;
}) {
  return (
    <button
      data-no-drag
      onClick={onClick}
      disabled={disabled}
      title={title}
      style={{
        padding: "3px 8px", borderRadius: "3px", border: "1px solid #504945",
        background: "transparent",
        color: disabled ? "#504945" : "#a89984",
        fontSize: "12px", fontFamily: "inherit",
        cursor: disabled ? "not-allowed" : "pointer",
      }}
    >
      {children}
    </button>
  );
}

function StatusDot({ active, label, color = "#b8bb26" }: { active: boolean; label: string; color?: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: "4px", fontSize: "10px", color: active ? color : "#504945" }}>
      <div style={{
        width: "6px", height: "6px", borderRadius: "50%",
        background: active ? color : "#504945",
        boxShadow: active ? `0 0 6px ${color}` : "none",
      }} />
      {label}
    </div>
  );
}

function ModeBadge({ label, active, color = "#b8bb26" }: { label: string; active: boolean; color?: string }) {
  return (
    <div style={{
      padding: "4px 10px", borderRadius: "4px", fontSize: "11px", fontWeight: 600,
      background: active ? `${color}15` : "rgba(80, 73, 69, 0.3)",
      color: active ? color : "#665c54",
      border: `1px solid ${active ? `${color}30` : "transparent"}`,
    }}>
      {label}
    </div>
  );
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <div style={{ fontSize: "10px", color: "#665c54", textTransform: "uppercase", letterSpacing: "1px" }}>
      {children}
    </div>
  );
}

function Spinner() {
  const [dots, setDots] = useState(".");
  useEffect(() => {
    const t = setInterval(() => setDots((d) => (d.length >= 3 ? "." : d + ".")), 400);
    return () => clearInterval(t);
  }, []);
  return <span style={{ fontFamily: "monospace", color: "#d79921", minWidth: "16px" }}>{dots}</span>;
}

function TranscriptLine({ entry }: { entry: TranscriptEntry }) {
  const isUser = entry.speaker === "user";
  const time = new Date(entry.timestamp * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  return (
    <div style={{
      display: "flex", gap: "8px", fontSize: "12px", lineHeight: "1.4",
      padding: "4px 8px", borderRadius: "4px",
      background: isUser ? "rgba(184, 187, 38, 0.06)" : "rgba(131, 165, 152, 0.06)",
    }}>
      <span style={{ color: "#504945", fontSize: "10px", flexShrink: 0, paddingTop: "2px", fontVariantNumeric: "tabular-nums" }}>{time}</span>
      <span style={{ color: isUser ? "#b8bb26" : "#83a598", fontWeight: 600, fontSize: "10px", flexShrink: 0, paddingTop: "2px", minWidth: "32px" }}>
        {isUser ? "YOU" : "THEM"}
      </span>
      <span style={{ color: "#ebdbb2" }}>{entry.text}</span>
    </div>
  );
}

export default App;
