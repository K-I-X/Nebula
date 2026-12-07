package main

import (
	"context"
	_ "embed"
	"encoding/json"
	"net/url"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"syscall"
	"time"
	"unsafe"

	webview2 "github.com/jchv/go-webview2"
)

func init() { runtime.LockOSThread() } // the window and WebView2 live on the main thread

//go:embed ui/icon.png
var iconPNG []byte

var (
	user32            = syscall.NewLazyDLL("user32.dll")
	pSetWindowLongPtr = user32.NewProc("SetWindowLongPtrW")
	pCallWindowProc   = user32.NewProc("CallWindowProcW")
	pSetWindowPos     = user32.NewProc("SetWindowPos")
	pShowWindow       = user32.NewProc("ShowWindow")
	pIsZoomed         = user32.NewProc("IsZoomed")
	pReleaseCapture   = user32.NewProc("ReleaseCapture")
	pPostMessage      = user32.NewProc("PostMessageW")
	pSendMessage      = user32.NewProc("SendMessageW")
	pGetSystemMetrics = user32.NewProc("GetSystemMetrics")
	pCreateIcon       = user32.NewProc("CreateIconFromResourceEx")
)

var oldProc uintptr

// frameless drops the Windows title bar: the page starts at the window's top edge and draws its own buttons.
// The side and bottom edges stay (invisible on Windows 10 and 11), so the window can still be resized there.
func frameless(hwnd, msg, wp uintptr, lp *[4]int32) uintptr {
	if msg == 0x0083 && wp != 0 { // WM_NCCALCSIZE; lp points at NCCALCSIZE_PARAMS, whose first field is the new window rect
		top := lp[1]
		pCallWindowProc.Call(oldProc, hwnd, msg, wp, uintptr(unsafe.Pointer(lp)))
		lp[1] = top
		if z, _, _ := pIsZoomed.Call(hwnd); z != 0 { // a maximized window hangs its frame off-screen
			f, _, _ := pGetSystemMetrics.Call(33)   // SM_CYFRAME
			pad, _, _ := pGetSystemMetrics.Call(92) // SM_CXPADDEDBORDER
			lp[1] += int32(f + pad)
		}
		return 0
	}
	ret, _, _ := pCallWindowProc.Call(oldProc, hwnd, msg, wp, uintptr(unsafe.Pointer(lp)))
	return ret
}

func fail(text string) {
	t, _ := syscall.UTF16PtrFromString(text)
	c, _ := syscall.UTF16PtrFromString("Nebula")
	user32.NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x10) // MB_ICONERROR
}

func openWindow(url, dir string) {
	w := webview2.NewWithOptions(webview2.WebViewOptions{
		DataPath:      filepath.Join(dir, "WebView2"),
		AutoFocus:     true,
		WindowOptions: webview2.WindowOptions{Title: "Nebula", Width: 1100, Height: 760, Center: true},
	})
	if w == nil {
		fail("Nebula needs the Microsoft Edge WebView2 Runtime, which comes with Windows 11 and most Windows 10 PCs. Get it from go.microsoft.com/fwlink/p/?LinkId=2124703, then open Nebula again.")
		return
	}
	defer w.Destroy()
	hwnd := uintptr(w.Window())
	for big, size := range []uintptr{16, 32} { // the icon in the taskbar and Alt+Tab
		if h, _, _ := pCreateIcon.Call(uintptr(unsafe.Pointer(&iconPNG[0])), uintptr(len(iconPNG)), 1, 0x00030000, size, size, 0); h != 0 {
			pSendMessage.Call(hwnd, 0x0080, uintptr(big), h) // WM_SETICON
		}
	}
	oldProc, _, _ = pSetWindowLongPtr.Call(hwnd, ^uintptr(3), syscall.NewCallback(frameless)) // GWLP_WNDPROC (-4)
	pSetWindowPos.Call(hwnd, 0, 0, 0, 0, 0, 0x0020|0x0001|0x0002|0x0004)                      // SWP_FRAMECHANGED|NOSIZE|NOMOVE|NOZORDER
	w.SetSize(560, 420, webview2.HintMin)
	// Nebula's own window buttons, and dragging the window by its top strip.
	w.Bind("nebulaOpen", openLink)
	// The Windows folder picker, on its own thread so Nebula's window keeps running; the page hears back
	// through nebulaFolderPicked (an empty path when cancelled).
	w.Bind("nebulaPickFolder", func() {
		go func() {
			path := pickFolder(hwnd)
			b, _ := json.Marshal(path)
			w.Dispatch(func() { w.Eval("window.nebulaFolderPicked && nebulaFolderPicked(" + string(b) + ")") })
		}()
	})
	w.Bind("nebulaWindow", func(action string) bool { // answers whether the window is now maximized
		switch action {
		case "drag":
			pReleaseCapture.Call()
			pPostMessage.Call(hwnd, 0x00A1, 2, 0) // WM_NCLBUTTONDOWN on HTCAPTION: Windows moves (and snaps) the window
		case "min":
			pShowWindow.Call(hwnd, 6) // SW_MINIMIZE
		case "max":
			if z, _, _ := pIsZoomed.Call(hwnd); z != 0 {
				pShowWindow.Call(hwnd, 9) // SW_RESTORE
			} else {
				pShowWindow.Call(hwnd, 3) // SW_MAXIMIZE
			}
		case "close":
			pPostMessage.Call(hwnd, 0x0010, 0, 0) // WM_CLOSE
		}
		z, _, _ := pIsZoomed.Call(hwnd)
		return z != 0
	})
	w.Navigate(url)
	w.Run()
}

// command runs a program with no console window popping up. Stop ends the whole process tree:
// npm installs start the real program from a .cmd file, and killing only that would leave it running.
func command(ctx context.Context, exe string, args ...string) *exec.Cmd {
	hidden := func() *syscall.SysProcAttr { return &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} } // CREATE_NO_WINDOW
	cmd := exec.CommandContext(ctx, exe, args...)
	cmd.SysProcAttr = hidden()
	cmd.Cancel = func() error { // Go calls this only while the program is still running
		kill := exec.Command("taskkill", "/T", "/F", "/PID", strconv.Itoa(cmd.Process.Pid))
		kill.SysProcAttr = hidden()
		return kill.Run()
	}
	cmd.WaitDelay = 5 * time.Second
	return cmd
}

// openLink opens a link from a reply in the default browser. Only web links: never files or other programs.
func openLink(link string) {
	if u, err := url.Parse(link); err == nil && (u.Scheme == "https" || u.Scheme == "http") && u.Host != "" {
		exec.Command("rundll32", "url.dll,FileProtocolHandler", u.String()).Start()
	}
}

var (
	shell32        = syscall.NewLazyDLL("shell32.dll")
	ole32          = syscall.NewLazyDLL("ole32.dll")
	pBrowseFolder  = shell32.NewProc("SHBrowseForFolderW")
	pPathFromID    = shell32.NewProc("SHGetPathFromIDListW")
	pCoInitialize  = ole32.NewProc("CoInitializeEx")
	pCoUninit      = ole32.NewProc("CoUninitialize")
	pCoTaskMemFree = ole32.NewProc("CoTaskMemFree")
)

// pickFolder shows Windows' folder picker and returns the chosen folder, or "" when cancelled.
func pickFolder(owner uintptr) string {
	runtime.LockOSThread() // COM and the dialog stay on this one thread
	defer runtime.UnlockOSThread()
	pCoInitialize.Call(0, 2) // COINIT_APARTMENTTHREADED, needed by the new-style dialog
	defer pCoUninit.Call()
	title, _ := syscall.UTF16PtrFromString("Choose the folder Nebula works in. It can only change files inside it.")
	name := make([]uint16, 260)
	bi := struct { // BROWSEINFOW
		Owner, Root uintptr
		Name, Title *uint16
		Flags       uint32
		Callback    uintptr
		Param       uintptr
		Image       int32
	}{Owner: owner, Name: &name[0], Title: title, Flags: 0x1 | 0x10 | 0x40} // only folders, an edit box, the new style
	pidl, _, _ := pBrowseFolder.Call(uintptr(unsafe.Pointer(&bi)))
	if pidl == 0 {
		return ""
	}
	defer pCoTaskMemFree.Call(pidl)
	path := make([]uint16, 1024)
	if ok, _, _ := pPathFromID.Call(pidl, uintptr(unsafe.Pointer(&path[0]))); ok == 0 {
		return ""
	}
	return syscall.UTF16ToString(path)
}
