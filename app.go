package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"time"

	"github.com/wailsapp/wails/v2/pkg/runtime"

	"phantom/internal/config"
	"phantom/internal/hotkey"
	"phantom/internal/ipc"
	"phantom/internal/overlay"
	"phantom/internal/storage"
)

// App struct holds the core Phantom dependencies
type App struct {
	ctx            context.Context
	cfg            *config.Config
	db             *storage.DB
	hub            *ipc.Hub
	hotkeyListener *hotkey.Listener
	hwnd           uintptr
	overlayVisible bool
	audioEnabled   bool
	screenEnabled  bool
}

// NewApp creates a new App with all dependencies
func NewApp(cfg *config.Config, db *storage.DB, hub *ipc.Hub) *App {
	return &App{
		cfg:            cfg,
		db:             db,
		hub:            hub,
		hotkeyListener: hotkey.NewListener(),
		overlayVisible: true,
		audioEnabled:   cfg.Audio.Enabled,
		screenEnabled:  cfg.Screen.Enabled,
	}
}

// startup is called when the app starts
func (a *App) startup(ctx context.Context) {
	a.ctx = ctx
	log.Println("[Phantom] Application started")

	// Send config + active voice guide to Python as soon as it connects
	a.hub.OnConnect(func() {
		voiceGuide := "Respond naturally. No personality profile loaded yet."
		if _, vg, _, err := a.db.GetProfile(a.cfg.Personality.ActiveProfile); err == nil && vg != "" {
			voiceGuide = vg
		}
		if err := a.hub.Send(ipc.MsgInitConfig, map[string]interface{}{
			"provider":    a.cfg.LLM.Provider,
			"api_key":     a.cfg.LLM.APIKey,
			"model":       a.cfg.LLM.Model,
			"max_tokens":  a.cfg.LLM.MaxTokens,
			"voice_guide": voiceGuide,
		}); err != nil {
			log.Printf("[Phantom] Failed to send init config: %v", err)
		} else {
			log.Printf("[Phantom] Sent init config to AI service (provider=%s, model=%s)", a.cfg.LLM.Provider, a.cfg.LLM.Model)
		}
		runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
	})

	// Register IPC handlers
	a.hub.Handle(ipc.MsgSuggestionResult, func(payload json.RawMessage) {
		log.Printf("[Phantom] Received suggestion: %s", string(payload))
		runtime.EventsEmit(a.ctx, "suggestion", string(payload))
	})

	a.hub.Handle(ipc.MsgStatus, func(payload json.RawMessage) {
		log.Printf("[Phantom] AI service status: %s", string(payload))
	})

	a.hub.Handle(ipc.MsgTranscriptSegment, func(payload json.RawMessage) {
		log.Printf("[Phantom] Transcript: %s", string(payload))
		runtime.EventsEmit(a.ctx, "transcript", string(payload))
	})

	// Interview flow handlers
	a.hub.Handle(ipc.MsgInterviewQuestions, func(payload json.RawMessage) {
		log.Println("[Phantom] Received interview questions")
		runtime.EventsEmit(a.ctx, "interviewQuestions", string(payload))
	})

	a.hub.Handle(ipc.MsgInterviewResult, func(payload json.RawMessage) {
		log.Println("[Phantom] Received interview result — saving profile")

		var result struct {
			ProfileName string `json:"profile_name"`
			VoiceGuide  string `json:"voice_guide"`
			RawData     string `json:"raw_data"`
		}

		if err := json.Unmarshal(payload, &result); err != nil {
			log.Printf("[Phantom] Error parsing interview result: %v", err)
			return
		}

		// Save to database
		if err := a.db.SaveProfile(result.ProfileName, result.VoiceGuide, result.RawData); err != nil {
			log.Printf("[Phantom] Error saving profile: %v", err)
			runtime.EventsEmit(a.ctx, "interviewComplete", `{"success": false, "error": "Failed to save profile"}`)
			return
		}

		// Update active profile
		a.cfg.Personality.ActiveProfile = result.ProfileName

		log.Printf("[Phantom] Profile '%s' saved successfully", result.ProfileName)
		runtime.EventsEmit(a.ctx, "interviewComplete", fmt.Sprintf(`{"success": true, "profile_name": "%s"}`, result.ProfileName))
		runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
	})

	// Register hotkey handlers
	a.hotkeyListener.OnHotkey(hotkey.HotkeyPanic, a.handlePanic)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyToggleOverlay, a.handleToggleOverlay)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyToggleListen, a.handleToggleListen)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyToggleVision, a.handleToggleVision)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyNextSuggestion, a.handleNextSuggestion)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyRephrase, a.handleRephrase)

	// Start hotkey listener in background
	go func() {
		if err := a.hotkeyListener.Start(); err != nil {
			log.Printf("[Phantom] Hotkey listener error: %v", err)
		}
	}()
}

// domReady is called after front-end resources have been loaded
func (a *App) domReady(ctx context.Context) {
	log.Println("[Phantom] Frontend ready")

	go func() {
		time.Sleep(500 * time.Millisecond)
		a.setupOverlay()
	}()
}

func (a *App) setupOverlay() {
	hwnd, err := overlay.FindPhantomWindow()
	if err != nil {
		log.Printf("[Phantom] WARNING: Could not find window handle: %v", err)
		return
	}
	a.hwnd = hwnd

	if err := overlay.SetupOverlayWindow(hwnd, a.cfg.Overlay.Opacity); err != nil {
		log.Printf("[Phantom] WARNING: Failed to setup overlay: %v", err)
		return
	}

	log.Println("[Phantom] ✓ Overlay fully configured — invisible to screen capture")
}

func (a *App) shutdown(ctx context.Context) {
	log.Println("[Phantom] Shutting down")
	a.hotkeyListener.Stop()

	if a.audioEnabled {
		a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
			"mode": "audio", "enabled": false,
		})
	}
}

// --- Hotkey handlers ---

func (a *App) handlePanic() {
	log.Println("[Phantom] PANIC — hiding overlay and stopping all capture")

	if a.audioEnabled {
		a.audioEnabled = false
		a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
			"mode": "audio", "enabled": false,
		})
	}
	if a.screenEnabled {
		a.screenEnabled = false
		a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
			"mode": "screen", "enabled": false,
		})
	}

	a.overlayVisible = false
	runtime.WindowHide(a.ctx)
	runtime.EventsEmit(a.ctx, "panic", true)
	runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
}

func (a *App) handleToggleOverlay() {
	a.overlayVisible = !a.overlayVisible
	if a.overlayVisible {
		runtime.WindowShow(a.ctx)
		if a.hwnd != 0 {
			overlay.HideFromTaskbar(a.hwnd)
		}
		log.Println("[Phantom] Overlay shown")
	} else {
		runtime.WindowHide(a.ctx)
		log.Println("[Phantom] Overlay hidden")
	}
	runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
}

func (a *App) handleToggleListen() {
	a.audioEnabled = !a.audioEnabled
	a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
		"mode": "audio", "enabled": a.audioEnabled,
	})
	if a.audioEnabled {
		log.Println("[Phantom] Audio listening: ON")
	} else {
		log.Println("[Phantom] Audio listening: OFF")
	}
	runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
}

func (a *App) handleToggleVision() {
	a.screenEnabled = !a.screenEnabled
	a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
		"mode": "screen", "enabled": a.screenEnabled,
	})
	if a.screenEnabled {
		log.Println("[Phantom] Screen vision: ON")
	} else {
		log.Println("[Phantom] Screen vision: OFF")
	}
	runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
}

func (a *App) handleNextSuggestion() {
	// Tell the frontend to cycle to the next suggestion (or request one if none exist)
	runtime.EventsEmit(a.ctx, "nextSuggestion", nil)
}

func (a *App) handleRephrase() {
	// Tell the frontend to request fresh suggestions
	runtime.EventsEmit(a.ctx, "rephraseSuggestion", nil)
}

// --- Frontend bindings ---

func (a *App) GetStatus() map[string]interface{} {
	return map[string]interface{}{
		"aiConnected":    a.hub.IsConnected(),
		"audioEnabled":   a.audioEnabled,
		"screenEnabled":  a.screenEnabled,
		"overlayVisible": a.overlayVisible,
		"activeProfile":  a.cfg.Personality.ActiveProfile,
	}
}

func (a *App) GetProfiles() ([]string, error) {
	profiles, err := a.db.ListProfiles()
	if err != nil {
		return nil, fmt.Errorf("failed to list profiles: %w", err)
	}
	return profiles, nil
}

// StartInterview tells the Python AI service to send interview questions
func (a *App) StartInterview() {
	log.Println("[Phantom] Starting personality interview")
	a.hub.Send(ipc.MsgInterviewStart, map[string]interface{}{})
}

// SubmitInterview sends completed interview answers to the Python AI service
func (a *App) SubmitInterview(profileName string, answers map[string]string) {
	log.Printf("[Phantom] Submitting interview for profile '%s'", profileName)
	a.hub.Send(ipc.MsgInterviewSubmit, map[string]interface{}{
		"profile_name": profileName,
		"answers":      answers,
	})
}

// GetProfileVoiceGuide returns the voice guide for a given profile
func (a *App) GetProfileVoiceGuide(profileName string) (string, error) {
	_, voiceGuide, _, err := a.db.GetProfile(profileName)
	if err != nil {
		return "", fmt.Errorf("profile not found: %w", err)
	}
	return voiceGuide, nil
}

// RequestSuggestion asks the AI service to generate response suggestions.
// Set rephrase=true to signal that fresh alternatives are needed.
func (a *App) RequestSuggestion(rephrase bool) {
	log.Printf("[Phantom] Requesting suggestions (rephrase=%v)", rephrase)
	runtime.EventsEmit(a.ctx, "suggestionLoading", true)
	a.hub.Send(ipc.MsgSuggestionRequest, map[string]interface{}{
		"rephrase": rephrase,
	})
}

// SwitchProfile changes the active personality profile.
func (a *App) SwitchProfile(profileName string) error {
	_, voiceGuide, _, err := a.db.GetProfile(profileName)
	if err != nil {
		return fmt.Errorf("profile '%s' not found: %w", profileName, err)
	}

	a.cfg.Personality.ActiveProfile = profileName

	if err := a.hub.Send(ipc.MsgProfileSwitch, map[string]interface{}{
		"name":        profileName,
		"voice_guide": voiceGuide,
	}); err != nil {
		log.Printf("[Phantom] Failed to send profile switch: %v", err)
	}

	log.Printf("[Phantom] Active profile: %s", profileName)
	runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
	return nil
}

func (a *App) Doctor() map[string]interface{} {
	return map[string]interface{}{
		"config_loaded":    true,
		"db_connected":     true,
		"ai_service":       a.hub.IsConnected(),
		"active_profile":   a.cfg.Personality.ActiveProfile,
		"ipc_address":      fmt.Sprintf("%s:%d", a.cfg.IPC.Host, a.cfg.IPC.Port),
		"llm_provider":     a.cfg.LLM.Provider,
		"api_key_set":      a.cfg.LLM.APIKey != "",
		"window_handle":    fmt.Sprintf("0x%X", a.hwnd),
		"capture_excluded": a.hwnd != 0,
	}
}

func (a *App) ShowOverlay() {
	a.overlayVisible = true
	runtime.WindowShow(a.ctx)
	if a.hwnd != 0 {
		overlay.HideFromTaskbar(a.hwnd)
	}
}

func (a *App) HideOverlay() {
	a.overlayVisible = false
	runtime.WindowHide(a.ctx)
}
