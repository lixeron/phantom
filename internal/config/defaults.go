package config

// DefaultConfig returns a Config populated with sensible defaults
func DefaultConfig() *Config {
	return &Config{
		General: GeneralConfig{
			LogLevel: "info",
		},
		LLM: LLMConfig{
			Provider:  "anthropic",
			APIKey:    "",
			Model:     "claude-sonnet-4-20250514",
			MaxTokens: 1024,
		},
		Audio: AudioConfig{
			Enabled:             false,
			BufferMs:            3000,
			StrideMs:            1000,
			TranscriptionEngine: "faster_whisper",
			WhisperModel:        "base",
		},
		Screen: ScreenConfig{
			Enabled:            false,
			CaptureIntervalSec: 5,
			ResizeWidth:        1280,
		},
		Overlay: OverlayConfig{
			Opacity:   0.9,
			PositionX: 100,
			PositionY: 100,
			Width:     400,
			Height:    600,
		},
		Hotkeys: HotkeyConfig{
			ToggleListen:     "M",
			ToggleVision:     "Ctrl+Shift+V",
			NextSuggestion:   "Ctrl+Shift+Space",
			Rephrase:         "Ctrl+Shift+R",
			SwitchProfile:    "Ctrl+Shift+P",
			ToggleBriefing:   "Ctrl+Shift+B",
			Panic:            "Ctrl+Shift+Escape",
			ToggleOverlay:    "Ctrl+Shift+H",
			ToggleTranscript: "Ctrl+Shift+L",
		},
		IPC: IPCConfig{
			Port: 9723,
			Host: "127.0.0.1",
		},
		Storage: StorageConfig{
			DBPath: "phantom.db",
		},
		Personality: PersonalityConfig{
			ActiveProfile: "default",
		},
	}
}
