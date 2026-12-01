package update

import (
	"encoding/json"
	"os"
	"path/filepath"
	"time"
)

// A new version is on probation until it has run for HealthyAfter. If it
// starts MaxFailedStarts times without getting there (it keeps crashing or
// failing), the agent goes back to the version it replaced and never
// installs that one again (Blocked).
const (
	probationFile   = "probation.json"
	blockedFile     = "blocked.json"
	MaxFailedStarts = 3
	HealthyAfter    = 5 * time.Minute
)

type probation struct {
	Version string    `json:"version"`
	Starts  int       `json:"starts"`
	Since   time.Time `json:"since"`
}

func startProbation(dir, version string) {
	data, _ := json.Marshal(probation{Version: version, Since: time.Now().UTC()})
	_ = os.WriteFile(filepath.Join(dir, probationFile), data, 0o600)
}

// Starting is called as the agent starts. It counts the start of a version on
// probation and reports whether it has now failed too often (roll back).
func Starting(dir, version string) (rollBack bool) {
	path := filepath.Join(dir, probationFile)
	data, err := os.ReadFile(path)
	if err != nil {
		return false
	}
	var p probation
	if json.Unmarshal(data, &p) != nil || p.Version != version {
		_ = os.Remove(path) // left over from another version
		return false
	}
	p.Starts++
	if p.Starts > MaxFailedStarts {
		_ = os.Remove(path)
		return true
	}
	data, _ = json.Marshal(p)
	_ = os.WriteFile(path, data, 0o600)
	return false
}

// Healthy ends the probation: this version has run for HealthyAfter.
func Healthy(dir string) { _ = os.Remove(filepath.Join(dir, probationFile)) }

// Block records a version that failed, so it's never installed again.
func Block(dir, version string) {
	var list []string
	if data, err := os.ReadFile(filepath.Join(dir, blockedFile)); err == nil {
		_ = json.Unmarshal(data, &list)
	}
	for _, v := range list {
		if v == version {
			return
		}
	}
	list = append(list, version)
	data, _ := json.Marshal(list)
	_ = os.MkdirAll(dir, 0o700)
	_ = os.WriteFile(filepath.Join(dir, blockedFile), data, 0o600)
}

// Blocked reports whether a version failed here before.
func Blocked(dir, version string) bool {
	data, err := os.ReadFile(filepath.Join(dir, blockedFile))
	if err != nil {
		return false
	}
	var list []string
	_ = json.Unmarshal(data, &list)
	for _, v := range list {
		if v == version {
			return true
		}
	}
	return false
}
