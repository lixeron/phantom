package overlay

import (
	"fmt"
	"log"
	"syscall"
	"unsafe"
)

var (
	user32                         = syscall.NewLazyDLL("user32.dll")
	procSetWindowDisplayAffinity   = user32.NewProc("SetWindowDisplayAffinity")
	procFindWindow                 = user32.NewProc("FindWindowW")
	procSetWindowLongPtr           = user32.NewProc("SetWindowLongPtrW")
	procGetWindowLongPtr           = user32.NewProc("GetWindowLongPtrW")
	procSetWindowPos               = user32.NewProc("SetWindowPos")
	procSetLayeredWindowAttributes = user32.NewProc("SetLayeredWindowAttributes")
	procEnumWindows                = user32.NewProc("EnumWindows")
	procGetWindowThreadProcessId   = user32.NewProc("GetWindowThreadProcessId")
)

const (
	// SetWindowDisplayAffinity flags
	WDA_NONE               = 0x00000000
	WDA_EXCLUDEFROMCAPTURE = 0x00000011

	// Window styles
	GWL_EXSTYLE      = -20
	GWL_EXSTYLE_UINT = 0xFFFFFFEC // -20 as unsigned 32-bit
	WS_EX_TOPMOST    = 0x00000008
	WS_EX_LAYERED    = 0x00080000
	WS_EX_TOOLWINDOW = 0x00000080 // Hides from taskbar
	WS_EX_NOACTIVATE = 0x08000000

	// SetWindowPos flags
	HWND_TOPMOST   = ^uintptr(0) // -1 as uintptr
	SWP_NOMOVE     = 0x0002
	SWP_NOSIZE     = 0x0001
	SWP_NOACTIVATE = 0x0010

	// Layered window
	LWA_ALPHA = 0x00000002
)

// FindPhantomWindow finds the Wails window handle by enumerating windows
// owned by the current process
func FindPhantomWindow() (uintptr, error) {
	pid := uint32(syscall.Getpid())
	var foundHwnd uintptr

	callback := syscall.NewCallback(func(hwnd uintptr, lparam uintptr) uintptr {
		var windowPid uint32
		procGetWindowThreadProcessId.Call(hwnd, uintptr(unsafe.Pointer(&windowPid)))
		if windowPid == pid {
			foundHwnd = hwnd
			return 0 // stop enumerating
		}
		return 1 // continue
	})

	procEnumWindows.Call(callback, 0)

	if foundHwnd == 0 {
		return 0, fmt.Errorf("could not find Phantom window")
	}

	log.Printf("[Overlay] Found window handle: 0x%X", foundHwnd)
	return foundHwnd, nil
}

// ExcludeFromCapture makes the window invisible to screen capture software
func ExcludeFromCapture(hwnd uintptr) error {
	ret, _, err := procSetWindowDisplayAffinity.Call(hwnd, WDA_EXCLUDEFROMCAPTURE)
	if ret == 0 {
		return fmt.Errorf("SetWindowDisplayAffinity failed: %v", err)
	}
	log.Println("[Overlay] Window excluded from screen capture")
	return nil
}

// IncludeInCapture reverses ExcludeFromCapture (for debugging)
func IncludeInCapture(hwnd uintptr) error {
	ret, _, err := procSetWindowDisplayAffinity.Call(hwnd, WDA_NONE)
	if ret == 0 {
		return fmt.Errorf("SetWindowDisplayAffinity failed: %v", err)
	}
	log.Println("[Overlay] Window now visible to screen capture")
	return nil
}

// MakeAlwaysOnTop pins the window above all others
func MakeAlwaysOnTop(hwnd uintptr) error {
	ret, _, err := procSetWindowPos.Call(
		hwnd,
		HWND_TOPMOST,
		0, 0, 0, 0,
		SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE,
	)
	if ret == 0 {
		return fmt.Errorf("SetWindowPos failed: %v", err)
	}
	log.Println("[Overlay] Window set to always-on-top")
	return nil
}

// ApplyOverlayStyles adds extended window styles for overlay behavior:
// - WS_EX_TOOLWINDOW: hides from taskbar/alt-tab
// - WS_EX_LAYERED: enables transparency
// - WS_EX_NOACTIVATE: doesn't steal focus when clicked
func ApplyOverlayStyles(hwnd uintptr) error {
	// Get current extended style
	exStyle, _, _ := procGetWindowLongPtr.Call(hwnd, uintptr(GWL_EXSTYLE_UINT))

	// Add overlay styles
	newStyle := exStyle | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE

	ret, _, err := procSetWindowLongPtr.Call(hwnd, uintptr(GWL_EXSTYLE_UINT), newStyle)
	if ret == 0 {
		return fmt.Errorf("SetWindowLongPtr failed: %v", err)
	}
	log.Println("[Overlay] Applied overlay window styles (toolwindow, layered, noactivate)")
	return nil
}

// SetOpacity sets the window transparency (0 = fully transparent, 255 = fully opaque)
func SetOpacity(hwnd uintptr, opacity byte) error {
	ret, _, err := procSetLayeredWindowAttributes.Call(hwnd, 0, uintptr(opacity), LWA_ALPHA)
	if ret == 0 {
		return fmt.Errorf("SetLayeredWindowAttributes failed: %v", err)
	}
	return nil
}

// HideFromTaskbar reapplies the toolwindow style to keep the window out of the taskbar.
// Call this after every WindowShow since Wails may reset extended styles.
func HideFromTaskbar(hwnd uintptr) {
	exStyle, _, _ := procGetWindowLongPtr.Call(hwnd, uintptr(GWL_EXSTYLE_UINT))
	newStyle := exStyle | WS_EX_TOOLWINDOW
	procSetWindowLongPtr.Call(hwnd, uintptr(GWL_EXSTYLE_UINT), newStyle)
}

// SetupOverlayWindow applies all overlay properties to the Phantom window
func SetupOverlayWindow(hwnd uintptr, opacity float64) error {
	if err := ExcludeFromCapture(hwnd); err != nil {
		return fmt.Errorf("exclude from capture: %w", err)
	}

	if err := MakeAlwaysOnTop(hwnd); err != nil {
		return fmt.Errorf("always on top: %w", err)
	}

	if err := ApplyOverlayStyles(hwnd); err != nil {
		return fmt.Errorf("overlay styles: %w", err)
	}

	// Convert 0.0-1.0 to 0-255
	opacityByte := byte(opacity * 255)
	if err := SetOpacity(hwnd, opacityByte); err != nil {
		return fmt.Errorf("set opacity: %w", err)
	}

	log.Printf("[Overlay] Window fully configured (opacity: %.0f%%)", opacity*100)
	return nil
}
