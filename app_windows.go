package main

import (
	"context"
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

func fail(text string) {
	t, _ := syscall.UTF16PtrFromString(text)
	c, _ := syscall.UTF16PtrFromString("Saturn")
	syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x10) // MB_ICONERROR
}

func openWindow(url, dir string) {
	w := webview2.NewWithOptions(webview2.WebViewOptions{
		DataPath:      filepath.Join(dir, "WebView2"),
		AutoFocus:     true,
		WindowOptions: webview2.WindowOptions{Title: "Saturn", Width: 1100, Height: 760, Center: true},
	})
	if w == nil {
		fail("Saturn needs the Microsoft Edge WebView2 Runtime, which comes with Windows 11 and most Windows 10 PCs. Get it from go.microsoft.com/fwlink/p/?LinkId=2124703, then open Saturn again.")
		return
	}
	defer w.Destroy()
	w.SetSize(560, 420, webview2.HintMin)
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
