//go:build windows

package collectors

import (
	"errors"
	"testing"
)

func TestLiveMHz(t *testing.T) {
	perf := func(p uint64) []processorPerformance { return []processorPerformance{{PercentProcessorPerformance: p}} }
	cases := []struct {
		name  string
		rated float64
		perf  []processorPerformance
		err   error
		want  float64
	}{
		{"boosting", 1700, perf(128), nil, 2176},
		{"slowed down", 1700, perf(50), nil, 850},
		{"counter missing", 1700, nil, nil, 0},
		{"query failed", 1700, perf(100), errors.New("wmi"), 0},
		{"no rated speed", 0, perf(100), nil, 0},
		{"zero reading", 1700, perf(0), nil, 0},
		{"implausible", 1700, perf(400), nil, 0},
	}
	for _, c := range cases {
		if got := liveMHz(c.rated, c.perf, c.err); got != c.want {
			t.Errorf("%s: got %v, want %v", c.name, got, c.want)
		}
	}
}
