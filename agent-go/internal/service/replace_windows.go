//go:build windows

package service

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
)

// ReplaceInstalled swaps a verified new program in for the installed one while
// the service is running. Windows lets a running program's file be renamed
// (not deleted), so the current one becomes lectio-agent.exe.old and the new
// one takes its name; the service runs it from its next start. The .old copy
// is deleted by CleanOld once the new version runs.
func ReplaceInstalled(newExe string) error {
	dst := InstalledExe()
	self, _ := os.Executable()
	if !strings.EqualFold(filepath.Clean(self), filepath.Clean(dst)) {
		return errors.New("only the installed service updates itself")
	}
	old := dst + ".old"
	_ = os.Remove(old)
	if err := os.Rename(dst, old); err != nil {
		return err
	}
	if err := os.Rename(newExe, dst); err != nil {
		if err := copyFile(newExe, dst); err != nil {
			_ = os.Rename(old, dst) // put the working version back
			return err
		}
		_ = os.Remove(newExe)
	}
	return nil
}

// CleanOld removes the program file an update replaced (and one rolled back).
func CleanOld() {
	_ = os.Remove(InstalledExe() + ".old")
	_ = os.Remove(InstalledExe() + ".bad")
}

// RollBack puts the program an update replaced back in place; the failing
// one becomes lectio-agent.exe.bad (deleted later by CleanOld). The service
// runs the restored program from its next start.
func RollBack() error {
	dst := InstalledExe()
	old, bad := dst+".old", dst+".bad"
	if _, err := os.Stat(old); err != nil {
		return errors.New("no previous version to go back to")
	}
	_ = os.Remove(bad)
	if err := os.Rename(dst, bad); err != nil {
		return err
	}
	if err := os.Rename(old, dst); err != nil {
		_ = os.Rename(bad, dst)
		return err
	}
	return nil
}

// RunningInstalled reports whether this process is the installed service copy.
func RunningInstalled() bool {
	self, err := os.Executable()
	return err == nil && IsService() && strings.EqualFold(filepath.Clean(self), filepath.Clean(InstalledExe()))
}
