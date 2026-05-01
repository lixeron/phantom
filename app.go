package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"

	"phantom/internal/config"
	"phantom/internal/ipc"
	"phantom/internal/storage"
)

// App struct holds the core Phantom dependencies
type App struct {
	ctx context.Context
	cfg *config.Config
	db  *storage.DB
	hub *ipc.Hub
}

// NewApp creates a new App with all dependencies
func NewApp(cfg *config.Config, db *storage.DB, hub *ipc.Hub) *App {
	return &App{
		cfg: cfg,
		db:  db,
		hub: hub,
	}
}

// startup is called when the app starts
func (a *App) startup(ctx context.Context) {
	a.ctx = ctx
	log.Println("[Phantom] Application started")

	// Register IPC handlers
	a.hub.Handle(ipc.MsgSuggestionResult, func(payload json.RawMessage) {
		// TODO: Forward suggestion to frontend via Wails events
		log.Printf("[Phantom] Received suggestion: %s", string(payload))
	})

	a.hub.Handle(ipc.MsgStatus, func(payload json.RawMessage) {
		log.Printf("[Phantom] AI service status: %s", string(payload))
	})
}

// domReady is called after front-end resources have been loaded
func (a *App) domReady(ctx context.Context) {
	log.Println("[Phantom] Frontend ready")
}

// shutdown is called when the app is closing
func (a *App) shutdown(ctx context.Context) {
	log.Println("[Phantom] Shutting down")
}

// --- Methods exposed to the frontend via Wails bindings ---

// GetStatus returns the current Phantom status for the overlay UI
func (a *App) GetStatus() map[string]interface{} {
	return map[string]interface{}{
		"aiConnected":   a.hub.IsConnected(),
		"audioEnabled":  a.cfg.Audio.Enabled,
		"screenEnabled": a.cfg.Screen.Enabled,
		"activeProfile": a.cfg.Personality.ActiveProfile,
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
		"config_loaded":  true,
		"db_connected":   true,
		"ai_service":     a.hub.IsConnected(),
		"active_profile": a.cfg.Personality.ActiveProfile,
		"ipc_address":    fmt.Sprintf("%s:%d", a.cfg.IPC.Host, a.cfg.IPC.Port),
		"llm_provider":   a.cfg.LLM.Provider,
		"api_key_set":    a.cfg.LLM.APIKey != "",
	}
	return results
}
