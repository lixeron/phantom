package config

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/BurntSushi/toml"
)

// Config holds all Phantom configuration
type Config struct {
	General     GeneralConfig     `toml:"general"`
	LLM         LLMConfig         `toml:"llm"`
	Audio       AudioConfig       `toml:"audio"`
	Screen      ScreenConfig      `toml:"screen"`
	Overlay     OverlayConfig     `toml:"overlay"`
	Hotkeys     HotkeyConfig      `toml:"hotkeys"`
	IPC         IPCConfig         `toml:"ipc"`
	Storage     StorageConfig     `toml:"storage"`
	Personality PersonalityConfig `toml:"personality"`
}

type GeneralConfig struct {
	LogLevel string `toml:"log_level"`
}

type LLMConfig struct {
	Provider  string `toml:"provider"`
	APIKey    string `toml:"api_key"`
	Model     string `toml:"model"`
	MaxTokens int    `toml:"max_tokens"`
}

type AudioConfig struct {
	Enabled             bool   `toml:"enabled"`
	BufferMs            int    `toml:"buffer_ms"`
	StrideMs            int    `toml:"stride_ms"`
	TranscriptionEngine string `toml:"transcription_engine"`
	WhisperModel        string `toml:"whisper_model"`
}

type ScreenConfig struct {
	Enabled            bool `toml:"enabled"`
	CaptureIntervalSec int  `toml:"capture_interval_sec"`
	ResizeWidth        int  `toml:"resize_width"`
}

type OverlayConfig struct {
	Opacity   float64 `toml:"opacity"`
	PositionX int     `toml:"position_x"`
	PositionY int     `toml:"position_y"`
	Width     int     `toml:"width"`
	Height    int     `toml:"height"`
}

type HotkeyConfig struct {
	ToggleListen     string `toml:"toggle_listen"`
	ToggleVision     string `toml:"toggle_vision"`
	NextSuggestion   string `toml:"next_suggestion"`
	Rephrase         string `toml:"rephrase"`
	SwitchProfile    string `toml:"switch_profile"`
	ToggleBriefing   string `toml:"toggle_briefing"`
	Panic            string `toml:"panic"`
	ToggleOverlay    string `toml:"toggle_overlay"`
	ToggleTranscript string `toml:"toggle_transcript"`
}

type IPCConfig struct {
	Port int    `toml:"port"`
	Host string `toml:"host"`
}

type StorageConfig struct {
	DBPath string `toml:"db_path"`
}

type PersonalityConfig struct {
	ActiveProfile string `toml:"active_profile"`
}

// PhantomDir returns the path to ~/.phantom/
func PhantomDir() (string, error) {
	home, err := os.UserHomeDir()
	if err != nil {
		return "", fmt.Errorf("failed to get home directory: %w", err)
	}
	return filepath.Join(home, ".phantom"), nil
}

// Load reads the config file from ~/.phantom/phantom.toml
// Falls back to defaults if the file doesn't exist
func Load() (*Config, error) {
	cfg := DefaultConfig()

	phantomDir, err := PhantomDir()
	if err != nil {
		return cfg, err
	}

	configPath := filepath.Join(phantomDir, "phantom.toml")

	if _, err := os.Stat(configPath); os.IsNotExist(err) {
		// No config file — use defaults
		return cfg, nil
	}

	if _, err := toml.DecodeFile(configPath, cfg); err != nil {
		return nil, fmt.Errorf("failed to parse config %s: %w", configPath, err)
	}

	return cfg, nil
}

// EnsurePhantomDir creates ~/.phantom/ if it doesn't exist
func EnsurePhantomDir() error {
	phantomDir, err := PhantomDir()
	if err != nil {
		return err
	}
	return os.MkdirAll(phantomDir, 0755)
}

// DBFullPath returns the full path to the SQLite database
func (c *Config) DBFullPath() (string, error) {
	phantomDir, err := PhantomDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(phantomDir, c.Storage.DBPath), nil
}
