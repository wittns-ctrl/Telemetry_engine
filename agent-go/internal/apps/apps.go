// Package apps lists the PC's installed apps and the space each one takes,
// for "Apps using the most space" on the website (approved design A + C).
//
// The sizes are the ones Windows itself records for installed apps (what
// Settings > Apps shows), so a check takes a moment and reads no files. Some
// apps don't record a size; they are listed without one.
//
// The list goes to the server shortly after the agent starts, then once a day,
// and within seconds of the owner pressing "Check now" (the server says so on
// each check-in). Only names, publishers, sizes and install dates are sent.
package apps

import (
	"context"
	"log/slog"
	"sort"
	"strings"
	"time"

	"lectio/agent/internal/models"
)

// MaxApps caps one list (the server accepts up to this many).
const MaxApps = 1000

// Raw is one entry as Windows records it, before cleaning.
type Raw struct {
	Name        string
	Publisher   string
	SizeKB      uint64 // 0: not recorded
	InstallDate string // YYYYMMDD, or anything else Windows was given
	System      bool   // SystemComponent=1: hidden from Settings > Apps
	Parent      string // ParentKeyName: part of another app (an update or add-on)
	ReleaseType string // "Update", "Hotfix", "Security Update"...
}

// Clean turns Windows' entries into the list the website shows: what
// Settings > Apps lists (no hidden parts, updates or hotfixes), one row per
// app name (the biggest wins, as 32- and 64-bit copies are often both
// recorded), biggest first, then by name.
func Clean(raw []Raw) []models.InstalledApp {
	byName := map[string]models.InstalledApp{}
	for _, r := range raw {
		name := strings.TrimSpace(r.Name)
		if name == "" || r.System || strings.TrimSpace(r.Parent) != "" || isUpdate(r.ReleaseType) {
			continue
		}
		if len(name) > 200 {
			name = name[:200]
		}
		app := models.InstalledApp{Name: name, Publisher: cut(strings.TrimSpace(r.Publisher), 120), InstalledOn: date(r.InstallDate)}
		if r.SizeKB > 0 {
			mb := float64(r.SizeKB) / 1024
			mb = float64(int64(mb*10+0.5)) / 10
			app.SizeMB = &mb
		}
		key := strings.ToLower(name)
		if have, ok := byName[key]; ok && size(have) >= size(app) {
			continue
		}
		byName[key] = app
	}
	out := make([]models.InstalledApp, 0, len(byName))
	for _, a := range byName {
		out = append(out, a)
	}
	sort.Slice(out, func(i, j int) bool {
		if size(out[i]) != size(out[j]) {
			return size(out[i]) > size(out[j])
		}
		return strings.ToLower(out[i].Name) < strings.ToLower(out[j].Name)
	})
	if len(out) > MaxApps {
		out = out[:MaxApps]
	}
	return out
}

func size(a models.InstalledApp) float64 {
	if a.SizeMB == nil {
		return -1
	}
	return *a.SizeMB
}

func isUpdate(releaseType string) bool {
	switch strings.ToLower(strings.TrimSpace(releaseType)) {
	case "update", "hotfix", "security update", "service pack", "update rollup":
		return true
	}
	return false
}

// date turns Windows' YYYYMMDD into YYYY-MM-DD; anything else is dropped.
func date(s string) string {
	s = strings.TrimSpace(s)
	t, err := time.Parse("20060102", s)
	if err != nil || t.Year() < 1990 || t.After(time.Now().AddDate(0, 0, 1)) {
		return ""
	}
	return t.Format("2006-01-02")
}

func cut(s string, n int) string {
	if len(s) > n {
		return s[:n]
	}
	return s
}

// Checker sends the list after FirstAfter, then every Every, and soon after
// Wanted says the owner pressed "Check now".
type Checker struct {
	Send   func(ctx context.Context, list []models.InstalledApp) error
	Wanted func() bool
	List   func() ([]Raw, error) // nil: what Windows records (Installed)
	Log    *slog.Logger
	Now    func() time.Time // nil: time.Now

	FirstAfter time.Duration // default 1 minute: let the agent settle first
	Every      time.Duration // default 24 hours
	Poll       time.Duration // how often Wanted is looked at; default 5 s
	MinGap     time.Duration // "Check now" waits this long after a list; default 30 s
	RetryAfter time.Duration // after a failed send; default 15 minutes
}

func (c *Checker) Run(ctx context.Context) {
	now := c.Now
	if now == nil {
		now = time.Now
	}
	def := func(d, v time.Duration) time.Duration {
		if d <= 0 {
			return v
		}
		return d
	}
	every, poll := def(c.Every, 24*time.Hour), def(c.Poll, 5*time.Second)
	minGap, retry := def(c.MinGap, 30*time.Second), def(c.RetryAfter, 15*time.Minute)
	list := c.List
	if list == nil {
		list = Installed
	}

	next := now().Add(def(c.FirstAfter, time.Minute)) // when the next daily list is due
	var last time.Time                                // when a list last went out (or was tried)
	t := time.NewTicker(poll)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
		}
		at := now()
		asked := c.Wanted != nil && c.Wanted() && (last.IsZero() || at.Sub(last) >= minGap)
		if !asked && at.Before(next) {
			continue
		}
		last = at
		raw, err := list()
		if err == nil {
			err = c.Send(ctx, Clean(raw))
		}
		if err != nil {
			c.Log.Debug("couldn't send the installed apps", "error", err)
			next = at.Add(retry)
			continue
		}
		next = at.Add(every)
	}
}
