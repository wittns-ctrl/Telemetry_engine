//go:build !windows

package apps

import "errors"

// Installed is Windows-only for now.
func Installed() ([]Raw, error) {
	return nil, errors.New("listing installed apps is only supported on Windows")
}
