//go:build !windows

package main

import "errors"

func uninstallInBackground() error { return errors.New("uninstalling by itself only works on Windows") }
