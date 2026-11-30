//go:build windows

package main

import (
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

// uninstallInBackground removes the agent from this PC after it was removed
// from its account and the person agreed. The service can't delete its own
// program file while it runs, so a copy in the temp folder does the uninstall
// ("uninstall -removed -purge"), which stops this service first.
func uninstallInBackground() error {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	tmp := filepath.Join(os.TempDir(), "lectio-agent-uninstall.exe")
	if err := copyExe(self, tmp); err != nil {
		return err
	}
	cmd := exec.Command(tmp, "uninstall", "-removed", "-purge")
	const detached, newGroup = 0x00000008, 0x00000200 // DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: detached | newGroup, HideWindow: true}
	return cmd.Start()
}

func copyExe(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.Create(dst)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}
