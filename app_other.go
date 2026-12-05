//go:build !windows

package main

// Saturn is a Windows app. On other systems it runs in the browser, for development and tests.

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"time"
)

func fail(text string) { fmt.Fprintln(os.Stderr, text) }

func openWindow(url, dir string) {
	fmt.Println("Saturn is running at", url)
	select {}
}

func command(ctx context.Context, exe string, args ...string) *exec.Cmd {
	cmd := exec.CommandContext(ctx, exe, args...)
	cmd.WaitDelay = 5 * time.Second
	return cmd
}
