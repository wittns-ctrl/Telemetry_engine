package services

import (
	"context"
	"log/slog"
	"time"

	"lectio/agent/internal/collectors"
	"lectio/agent/internal/models"
)

// ProgramLister sends every running program every Every while Wanted says
// someone has "Show all programs" open on the website (the server says so on
// each check-in). Nothing is collected or sent otherwise.
type ProgramLister struct {
	Send   func(ctx context.Context, list []models.Process) error
	Wanted func() bool
	List   func(ctx context.Context) ([]models.Process, error) // nil: a ProcessSource
	Log    *slog.Logger
	Every  time.Duration
}

func (p *ProgramLister) Run(ctx context.Context) {
	every := p.Every
	if every <= 0 {
		every = 5 * time.Second
	}
	var src *collectors.ProcessSource
	t := time.NewTicker(every)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
		}
		if !p.Wanted() {
			src = nil // start fresh next time: rates are measured between samples
			continue
		}
		list := p.List
		if list == nil {
			if src == nil {
				src = &collectors.ProcessSource{}
			}
			list = src.All
		}
		procs, err := list(ctx)
		if err != nil {
			p.Log.Debug("couldn't list the running programs", "error", err)
			continue
		}
		if err := p.Send(ctx, procs); err != nil {
			p.Log.Debug("couldn't send the program list", "error", err)
		}
	}
}
