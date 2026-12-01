package services

import (
	"context"
	"sync/atomic"
	"testing"
	"time"

	"lectio/agent/internal/collectors"
	"lectio/agent/internal/models"
)

func TestProgramsAreSentOnlyWhileWanted(t *testing.T) {
	var wanted atomic.Bool
	var sent atomic.Int32
	p := &ProgramLister{
		Every:  10 * time.Millisecond,
		Wanted: wanted.Load,
		List: func(context.Context) ([]models.Process, error) {
			return []models.Process{{Name: "a.exe", PID: 1}}, nil
		},
		Send: func(_ context.Context, list []models.Process) error {
			if len(list) != 1 {
				t.Errorf("sent %d programs", len(list))
			}
			sent.Add(1)
			return nil
		},
		Log: quiet,
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go p.Run(ctx)
	time.Sleep(60 * time.Millisecond)
	if sent.Load() != 0 {
		t.Fatal("sent while nobody was looking")
	}
	wanted.Store(true)
	time.Sleep(60 * time.Millisecond)
	if sent.Load() == 0 {
		t.Fatal("nothing sent while wanted")
	}
	wanted.Store(false)
	time.Sleep(20 * time.Millisecond)
	n := sent.Load()
	time.Sleep(60 * time.Millisecond)
	if sent.Load() != n {
		t.Fatal("kept sending after the view closed")
	}
}

func TestEveryProgramIsListedOnThisPC(t *testing.T) {
	// The real reader, on this PC: with "all" it lists far more than the top 10.
	src := &collectors.ProcessSource{}
	ctx := context.Background()
	if _, err := src.All(ctx); err != nil {
		t.Skip("can't read processes here:", err)
	}
	time.Sleep(200 * time.Millisecond)
	list, err := src.All(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if len(list) < 15 {
		t.Fatalf("only %d programs listed", len(list))
	}
}
