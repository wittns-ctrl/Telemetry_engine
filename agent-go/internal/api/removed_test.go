package api

import (
	"context"
	"errors"
	"net/http"
	"sync/atomic"
	"testing"
	"time"
)

func TestGoneMeansRemovedAndTellsOnce(t *testing.T) {
	c := server(t, func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusGone) })
	var calls atomic.Int32
	done := make(chan struct{}, 4)
	c.OnRemoved(func() { calls.Add(1); done <- struct{}{} })
	for i := 0; i < 3; i++ {
		if _, err := c.NextFix(context.Background()); !errors.Is(err, ErrRemoved) {
			t.Fatalf("want ErrRemoved, got %v", err)
		}
	}
	select {
	case <-done:
	case <-time.After(2 * time.Second):
		t.Fatal("OnRemoved never ran")
	}
	time.Sleep(50 * time.Millisecond)
	if calls.Load() != 1 {
		t.Fatalf("OnRemoved ran %d times, want 1", calls.Load())
	}
}

func TestRemoveThisPCSendsDelete(t *testing.T) {
	var method, path, key string
	c := server(t, func(w http.ResponseWriter, r *http.Request) {
		method, path, key = r.Method, r.URL.Path, r.Header.Get("X-Device-Key")
		w.WriteHeader(http.StatusNoContent)
	})
	if err := c.RemoveThisPC(context.Background()); err != nil {
		t.Fatal(err)
	}
	if method != http.MethodDelete || path != "/api/v1/agent/device" || key == "" {
		t.Fatalf("sent %s %s (key %q)", method, path, key)
	}
}

func TestSettingsComeWithTheCheckIn(t *testing.T) {
	c := server(t, func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(`{"fix":null,"poll_seconds":10,"settings":{"location_enabled":true,"ai_scripts_enabled":true,"fix_level":"suggest"}}`))
	})
	next, err := c.NextFix(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if next.Settings == nil || !next.Settings.LocationEnabled || next.Settings.FixLevel != "suggest" {
		t.Fatalf("settings not read: %+v", next.Settings)
	}
}
