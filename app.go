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

	// Register IPC handlers
	a.hub.Handle(ipc.MsgSuggestionResult, func(payload json.RawMessage) {
		log.Printf("[Phantom] Received suggestion: %s", string(payload))
		runtime.EventsEmit(a.ctx, "suggestion", string(payload))
	})

	a.hub.Handle(ipc.MsgStatus, func(payload json.RawMessage) {
		log.Printf("[Phantom] AI service status: %s", string(payload))
	})

	// Handle transcript segments from Python and forward to frontend
	a.hub.Handle(ipc.MsgTranscriptSegment, func(payload json.RawMessage) {
		log.Printf("[Phantom] Transcript: %s", string(payload))
		runtime.EventsEmit(a.ctx, "transcript", string(payload))
	})

	// Register hotkey handlers
	a.hotkeyListener.OnHotkey(hotkey.HotkeyPanic, a.handlePanic)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyToggleOverlay, a.handleToggleOverlay)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyToggleListen, a.handleToggleListen)
	a.hotkeyListener.OnHotkey(hotkey.HotkeyToggleVision, a.handleToggleVision)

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

// setupOverlay finds the window handle and applies overlay properties
func (a *App) setupOverlay() {
	hwnd, err := overlay.FindPhantomWindow()
	if err != nil {
		log.Printf("[Phantom] WARNING: Could not find window handle: %v", err)
		log.Println("[Phantom] Screen capture exclusion will NOT be active")
		return
	}
	a.hwnd = hwnd

	if err := overlay.SetupOverlayWindow(hwnd, a.cfg.Overlay.Opacity); err != nil {
		log.Printf("[Phantom] WARNING: Failed to setup overlay: %v", err)
		return
	}

	log.Println("[Phantom] ✓ Overlay fully configured — invisible to screen capture")
}

// shutdown is called when the app is closing
func (a *App) shutdown(ctx context.Context) {
	log.Println("[Phantom] Shutting down")
	a.hotkeyListener.Stop()

	// Tell Python to stop audio
	if a.audioEnabled {
		a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
			"mode": "audio", "enabled": false,
		})
	}
}

// --- Hotkey handlers ---

func (a *App) handlePanic() {
	log.Println("[Phantom] PANIC — hiding overlay and stopping all capture")

	// Stop audio on Python side
	if a.audioEnabled {
		a.audioEnabled = false
		a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
			"mode": "audio", "enabled": false,
		})
	}

	// Stop screen capture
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

	// Send mode change to Python AI service
	a.hub.Send(ipc.MsgModeChange, map[string]interface{}{
		"mode":    "audio",
		"enabled": a.audioEnabled,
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
		"mode":    "screen",
		"enabled": a.screenEnabled,
	})

	if a.screenEnabled {
		log.Println("[Phantom] Screen vision: ON")
	} else {
		log.Println("[Phantom] Screen vision: OFF")
	}
	runtime.EventsEmit(a.ctx, "statusUpdate", a.GetStatus())
}

// --- Methods exposed to the frontend via Wails bindings ---

// GetStatus returns the current Phantom status for the overlay UI
func (a *App) GetStatus() map[string]interface{} {
	return map[string]interface{}{
		"aiConnected":    a.hub.IsConnected(),
		"audioEnabled":   a.audioEnabled,
		"screenEnabled":  a.screenEnabled,
		"overlayVisible": a.overlayVisible,
		"activeProfile":  a.cfg.Personality.ActiveProfile,
	}
}

// GetProfiles returns all available personality profiles
func (a *App) GetProfiles() ([]string, error) {
	profiles, err := a.db.ListProfiles()
	if err != nil {
		return nil, fmt.Errorf("failed to list profiles: %w", err)
	}
	return profiles, nil
}

// Doctor runs a diagnostic check and returns results
func (a *App) Doctor() map[string]interface{} {
	results := map[string]interface{}{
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
	return results
}

// ShowOverlay is callable from frontend or tray
func (a *App) ShowOverlay() {
	a.overlayVisible = true
	runtime.WindowShow(a.ctx)
	if a.hwnd != 0 {
		overlay.HideFromTaskbar(a.hwnd)
	}
}

// HideOverlay is callable from frontend or tray
func (a *App) HideOverlay() {
	a.overlayVisible = false
	runtime.WindowHide(a.ctx)
}
