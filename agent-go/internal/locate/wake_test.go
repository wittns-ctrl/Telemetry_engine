package locate

import (
	"context"
	"io"
	"log/slog"
	"sync/atomic"
	"testing"
	"time"

	"lectio/agent/internal/models"
)

type countingServer struct{ asked atomic.Int32 }

func (c *countingServer) LocationWanted(context.Context) (models.LocationWanted, error) {
	c.asked.Add(1)
	return models.LocationWanted{Wanted: false, PollSeconds: 1800}, nil
}
func (c *countingServer) ReportLocation(context.Context, models.LocationReport) error { return nil }

func TestWakeChecksAtOnce(t *testing.T) {
	srv := &countingServer{}
	wake := make(chan struct{}, 1)
	l := &Locator{Client: srv, Log: slog.New(slog.NewTextHandler(io.Discard, nil)), Wake: wake}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go l.Run(ctx)
	waitFor := func(n int32) {
		deadline := time.Now().Add(2 * time.Second)
		for srv.asked.Load() < n {
			if time.Now().After(deadline) {
				t.Fatalf("asked %d times, want %d", srv.asked.Load(), n)
			}
			time.Sleep(10 * time.Millisecond)
		}
	}
	waitFor(1)
	wake <- struct{}{} // the owner switched location on: no 30-minute wait
	waitFor(2)
}
