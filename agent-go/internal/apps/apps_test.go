package apps

import (
	"context"
	"io"
	"log/slog"
	"sync"
	"testing"
	"time"

	"lectio/agent/internal/models"
)

func TestCleanKeepsWhatSettingsShowsBiggestFirst(t *testing.T) {
	got := Clean([]Raw{
		{Name: "Small Tool", SizeKB: 2048, InstallDate: "20250314", Publisher: " Acme "},
		{Name: "Big Game", SizeKB: 100 * 1024 * 1024},
		{Name: "big game", SizeKB: 50 * 1024 * 1024}, // the 32-bit copy: the bigger one wins
		{Name: "Zoom"}, // no size recorded
		{Name: "Hidden Runtime", SizeKB: 999999, System: true},
		{Name: "Office Language Pack", SizeKB: 999999, Parent: "Office16"},
		{Name: "KB5000001", SizeKB: 999999, ReleaseType: "Security Update"},
		{Name: "   "},
	})
	if len(got) != 3 {
		t.Fatalf("want 3 apps, got %d: %+v", len(got), got)
	}
	if got[0].Name != "Big Game" || *got[0].SizeMB != 102400 {
		t.Errorf("first = %+v", got[0])
	}
	if got[1].Name != "Small Tool" || *got[1].SizeMB != 2 || got[1].InstalledOn != "2025-03-14" || got[1].Publisher != "Acme" {
		t.Errorf("second = %+v", got[1])
	}
	if got[2].Name != "Zoom" || got[2].SizeMB != nil {
		t.Errorf("an app without a size goes last, without one: %+v", got[2])
	}
}

func TestCleanDropsDatesItCantRead(t *testing.T) {
	for _, d := range []string{"", "14/03/2025", "19000101", "2025-03-14"} {
		if got := Clean([]Raw{{Name: "A", InstallDate: d}})[0].InstalledOn; got != "" {
			t.Errorf("%q gave %q", d, got)
		}
	}
}

type clock struct {
	mu sync.Mutex
	t  time.Time
}

func (c *clock) now() time.Time      { c.mu.Lock(); defer c.mu.Unlock(); return c.t }
func (c *clock) add(d time.Duration) { c.mu.Lock(); c.t = c.t.Add(d); c.mu.Unlock() }

func TestCheckerSendsAtStartDailyAndWhenAsked(t *testing.T) {
	clk := &clock{t: time.Date(2026, 12, 15, 9, 0, 0, 0, time.UTC)}
	var mu sync.Mutex
	sent, wanted := 0, false
	c := &Checker{
		Send:   func(context.Context, []models.InstalledApp) error { mu.Lock(); sent++; mu.Unlock(); return nil },
		Wanted: func() bool { mu.Lock(); defer mu.Unlock(); return wanted },
		List:   func() ([]Raw, error) { return []Raw{{Name: "A", SizeKB: 1024}}, nil },
		Log:    slog.New(slog.NewTextHandler(io.Discard, nil)),
		Now:    clk.now,
		Poll:   time.Millisecond, FirstAfter: time.Minute, Every: 24 * time.Hour, MinGap: 30 * time.Second,
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go c.Run(ctx)
	count := func() int { mu.Lock(); defer mu.Unlock(); return sent }
	wait := func(want int) {
		t.Helper()
		deadline := time.Now().Add(2 * time.Second)
		for count() != want && time.Now().Before(deadline) {
			time.Sleep(2 * time.Millisecond)
		}
		time.Sleep(20 * time.Millisecond) // and no more than that
		if got := count(); got != want {
			t.Fatalf("sent %d times, want %d", got, want)
		}
	}

	wait(0) // not before FirstAfter
	clk.add(time.Minute)
	wait(1)
	clk.add(time.Hour)
	wait(1) // not again until tomorrow…
	mu.Lock()
	wanted = true // …unless the owner presses "Check now"
	mu.Unlock()
	wait(2)
	clk.add(10 * time.Second)
	wait(2) // the server hasn't cleared the request yet: no repeat within MinGap
	mu.Lock()
	wanted = false
	mu.Unlock()
	clk.add(24 * time.Hour)
	wait(3)
}
