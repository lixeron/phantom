package hotkey

import (
	"fmt"
	"log"
	"runtime"
	"syscall"
	"unsafe"
)

var (
	user32               = syscall.NewLazyDLL("user32.dll")
	procRegisterHotKey   = user32.NewProc("RegisterHotKey")
	procUnregisterHotKey = user32.NewProc("UnregisterHotKey")
	procGetMessage       = user32.NewProc("GetMessageW")
)

const (
	// Modifier keys
	MOD_ALT     = 0x0001
	MOD_CONTROL = 0x0002
	MOD_SHIFT   = 0x0004
	MOD_WIN     = 0x0008

	// Virtual key codes
	VK_ESCAPE = 0x1B
	VK_SPACE  = 0x20
	VK_H      = 0x48
	VK_L      = 0x4C
	VK_M      = 0x4D
	VK_Q      = 0x51
	VK_R      = 0x52
	VK_V      = 0x56

	// Windows message
	WM_HOTKEY = 0x0312
)

// HotkeyID identifies which hotkey was pressed
type HotkeyID int

const (
	HotkeyPanic            HotkeyID = 1 // Ctrl+Shift+Q
	HotkeyToggleOverlay    HotkeyID = 2 // Ctrl+Shift+H
	HotkeyToggleListen     HotkeyID = 3 // Ctrl+Shift+M
	HotkeyToggleVision     HotkeyID = 4 // Ctrl+Shift+V
	HotkeyNextSuggestion   HotkeyID = 5 // Ctrl+Shift+Space — cycle to next suggestion
	HotkeyToggleTranscript HotkeyID = 6 // Ctrl+Shift+L
	HotkeyRephrase         HotkeyID = 7 // Ctrl+Shift+R — regenerate suggestions
)

// MSG is the Windows MSG struct
type MSG struct {
	Hwnd    uintptr
	Message uint32
	WParam  uintptr
	LParam  uintptr
	Time    uint32
	Pt      struct{ X, Y int32 }
}

// Listener manages global hotkey registration and event dispatch
type Listener struct {
	handlers map[HotkeyID]func()
	running  bool
	stop     chan struct{}
}

// NewListener creates a new hotkey listener
func NewListener() *Listener {
	return &Listener{
		handlers: make(map[HotkeyID]func()),
		stop:     make(chan struct{}),
	}
}

// OnHotkey registers a callback for a specific hotkey
func (l *Listener) OnHotkey(id HotkeyID, handler func()) {
	l.handlers[id] = handler
}

// Start registers all hotkeys and begins listening in a blocking loop.
// Must be called from a dedicated goroutine.
func (l *Listener) Start() error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	l.running = true

	// Register hotkeys
	hotkeys := []struct {
		id   HotkeyID
		mod  uint32
		vk   uint32
		name string
	}{
		{HotkeyPanic, MOD_CONTROL | MOD_SHIFT, VK_Q, "Panic (Ctrl+Shift+Q)"},
		{HotkeyToggleOverlay, MOD_CONTROL | MOD_SHIFT, VK_H, "Toggle Overlay (Ctrl+Shift+H)"},
		{HotkeyToggleListen, MOD_CONTROL | MOD_SHIFT, VK_M, "Toggle Listen (Ctrl+Shift+M)"},
		{HotkeyToggleVision, MOD_CONTROL | MOD_SHIFT, VK_V, "Toggle Vision (Ctrl+Shift+V)"},
		{HotkeyNextSuggestion, MOD_CONTROL | MOD_SHIFT, VK_SPACE, "Next Suggestion (Ctrl+Shift+Space)"},
		{HotkeyToggleTranscript, MOD_CONTROL | MOD_SHIFT, VK_L, "Toggle Transcript (Ctrl+Shift+L)"},
		{HotkeyRephrase, MOD_CONTROL | MOD_SHIFT, VK_R, "Rephrase (Ctrl+Shift+R)"},
	}

	for _, hk := range hotkeys {
		ret, _, err := procRegisterHotKey.Call(0, uintptr(hk.id), uintptr(hk.mod), uintptr(hk.vk))
		if ret == 0 {
			log.Printf("[Hotkey] Failed to register %s: %v", hk.name, err)
		} else {
			log.Printf("[Hotkey] Registered: %s", hk.name)
		}
	}

	defer func() {
		// Unregister all hotkeys on exit
		for _, hk := range hotkeys {
			procUnregisterHotKey.Call(0, uintptr(hk.id))
		}
		log.Println("[Hotkey] All hotkeys unregistered")
	}()

	// Message loop
	var msg MSG
	for l.running {
		ret, _, _ := procGetMessage.Call(
			uintptr(unsafe.Pointer(&msg)),
			0, 0, 0,
		)

		if ret == 0 {
			break // WM_QUIT
		}
		
		if msg.Message == WM_HOTKEY {
			id := HotkeyID(msg.WParam)
			if handler, ok := l.handlers[id]; ok {
				handler() // Run handler in separate goroutine to not block message loop
			}
		}

		// Check for stop signal
		select {
		case <-l.stop:
			l.running = false
		default:
		}
	}

	return nil
}

// Stop signals the listener to shut down
func (l *Listener) Stop() {
	close(l.stop)
	l.running = false
}

// FormatHotkeyName returns a human-readable name for a hotkey ID
func FormatHotkeyName(id HotkeyID) string {
	names := map[HotkeyID]string{
		HotkeyPanic:            "Panic",
		HotkeyToggleOverlay:    "Toggle Overlay",
		HotkeyToggleListen:     "Toggle Listen",
		HotkeyToggleVision:     "Toggle Vision",
		HotkeyNextSuggestion:   "Next Suggestion",
		HotkeyToggleTranscript: "Toggle Transcript",
		HotkeyRephrase:         "Rephrase",
	}
	if name, ok := names[id]; ok {
		return name
	}
	return fmt.Sprintf("Unknown(%d)", id)
}
