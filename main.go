package main

import (
	"embed"
	"log"

	"github.com/wailsapp/wails/v2"
	"github.com/wailsapp/wails/v2/pkg/options"
	"github.com/wailsapp/wails/v2/pkg/options/assetserver"
	"github.com/wailsapp/wails/v2/pkg/options/windows"

	"phantom/internal/config"
	"phantom/internal/ipc"
	"phantom/internal/storage"
)

//go:embed all:frontend/dist
var assets embed.FS

func main() {
	// Load configuration
	cfg, err := config.Load()
	if err != nil {
		log.Fatalf("[Phantom] Failed to load config: %v", err)
	}

	// Ensure ~/.phantom/ directory exists
	if err := config.EnsurePhantomDir(); err != nil {
		log.Fatalf("[Phantom] Failed to create phantom directory: %v", err)
	}

	// Initialize database
	dbPath, err := cfg.DBFullPath()
	if err != nil {
		log.Fatalf("[Phantom] Failed to resolve DB path: %v", err)
	}

	db, err := storage.NewDB(dbPath)
	if err != nil {
		log.Fatalf("[Phantom] Failed to open database: %v", err)
	}
	defer db.Close()

	// Initialize IPC hub
	hub := ipc.NewHub(cfg.IPC.Host, cfg.IPC.Port)
	hub.OnConnect(func() {
		log.Println("[Phantom] AI service connected — ready for suggestions")
	})
	hub.OnDisconnect(func() {
		log.Println("[Phantom] AI service disconnected")
	})

	// Start IPC server in background
	go func() {
		if err := hub.Start(); err != nil {
			log.Printf("[Phantom] IPC server error: %v", err)
		}
	}()

	// Create the app with dependencies
	app := NewApp(cfg, db, hub)

	// Start Wails with overlay-appropriate settings
	if err := wails.Run(&options.App{
		Title:            "Phantom",
		Width:            cfg.Overlay.Width,
		Height:           cfg.Overlay.Height,
		DisableResize:    false,
		Frameless:        true,
		StartHidden:      false,
		AlwaysOnTop:      true,
		BackgroundColour: &options.RGBA{R: 0, G: 0, B: 0, A: 0},
		AssetServer: &assetserver.Options{
			Assets: assets,
		},
		Windows: &windows.Options{
			WebviewIsTransparent: true,
			WindowIsTranslucent:  true,
			BackdropType:         windows.Mica,
		},
		OnStartup:  app.startup,
		OnDomReady: app.domReady,
		OnShutdown: app.shutdown,
		Bind: []interface{}{
			app,
		},
	}); err != nil {
		log.Fatalf("[Phantom] Wails error: %v", err)
	}
}
