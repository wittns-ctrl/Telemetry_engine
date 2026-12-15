package update

import (
	"bytes"
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

// slowGitHub serves a release whose program download honours Range requests
// and, while cut is set, sends only the first cut bytes and then goes quiet
// (a connection that drops mid-download).
type slowGitHub struct {
	*fakeGitHub
	mu      sync.Mutex
	cut     int      // >0: send this many bytes, then stall
	ranges  []string // Range headers seen on the program download
	release chan struct{}
}

func (g *slowGitHub) server(t *testing.T) *httptest.Server {
	g.release = make(chan struct{})
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.HasSuffix(r.URL.Path, "/agent-v"+g.latest+"/"+Asset) {
			g.fakeGitHub.handle(w, r)
			return
		}
		g.mu.Lock()
		g.ranges = append(g.ranges, r.Header.Get("Range"))
		cut := g.cut
		g.mu.Unlock()

		body, status := g.exe, http.StatusOK
		if rg := r.Header.Get("Range"); rg != "" {
			from, _ := strconv.Atoi(strings.TrimSuffix(strings.TrimPrefix(rg, "bytes="), "-"))
			if from >= len(g.exe) {
				w.WriteHeader(http.StatusRequestedRangeNotSatisfiable)
				return
			}
			body, status = g.exe[from:], http.StatusPartialContent
			w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", from, len(g.exe)-1, len(g.exe)))
		}
		w.Header().Set("Content-Length", strconv.Itoa(len(body)))
		w.WriteHeader(status)
		if cut > 0 && cut < len(body) {
			_, _ = w.Write(body[:cut])
			w.(http.Flusher).Flush()
			select { // go quiet until the client gives up or the test ends
			case <-r.Context().Done():
			case <-g.release:
			}
			return
		}
		_, _ = w.Write(body)
	}))
	t.Cleanup(func() { close(g.release); s.Close() })
	return s
}

func (g *slowGitHub) setCut(n int) { g.mu.Lock(); g.cut = n; g.mu.Unlock() }

func TestADroppedDownloadCarriesOnWhereItStopped(t *testing.T) {
	pub, priv := keys(t)
	exe := bytes.Repeat([]byte("lectio "), 20000) // 140 kB
	g := &slowGitHub{fakeGitHub: signedRelease(t, priv, "1.9.1", exe)}
	srv := g.server(t)
	c, installed := checker(t, srv, pub, "1.9.0")
	c.Stall = 300 * time.Millisecond

	g.setCut(50000)
	ok, err := c.CheckOnce(context.Background())
	if ok || err == nil || !strings.Contains(err.Error(), "no data arrived") {
		t.Fatalf("a stalled download should fail and say why: ok=%v err=%v", ok, err)
	}
	part := filepath.Join(c.Dir, "lectio-agent-1.9.1.exe.part")
	if fi, err := os.Stat(part); err != nil || fi.Size() != 50000 {
		t.Fatalf("what arrived should be kept: %v", err)
	}

	g.setCut(0)
	ok, err = c.CheckOnce(context.Background())
	if err != nil || !ok {
		t.Fatalf("second try: ok=%v err=%v", ok, err)
	}
	if len(*installed) != 1 || (*installed)[0] != string(exe) {
		t.Fatal("the resumed file should be installed whole")
	}
	if got := g.ranges[len(g.ranges)-1]; got != "bytes=50000-" {
		t.Fatalf("second try should ask only for the rest, sent Range %q", got)
	}
	if _, err := os.Stat(part); !os.IsNotExist(err) {
		t.Fatal("the half-download should be gone once installed")
	}
}

func TestASlowButSteadyDownloadIsNotCutOff(t *testing.T) {
	pub, priv := keys(t)
	exe := bytes.Repeat([]byte("x"), 4000)
	gh := signedRelease(t, priv, "1.9.1", exe)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.HasSuffix(r.URL.Path, "/"+Asset) || strings.Contains(r.URL.Path, "latest") {
			gh.handle(w, r)
			return
		}
		for i := 0; i < len(exe); i += 500 { // 8 pieces, 100 ms apart: longer than Stall overall
			_, _ = w.Write(exe[i : i+500])
			w.(http.Flusher).Flush()
			time.Sleep(100 * time.Millisecond)
		}
	}))
	t.Cleanup(srv.Close)
	c, installed := checker(t, srv, pub, "1.9.0")
	c.Stall = 400 * time.Millisecond
	ok, err := c.CheckOnce(context.Background())
	if err != nil || !ok || len(*installed) != 1 {
		t.Fatalf("ok=%v err=%v", ok, err)
	}
}

func TestACorruptHalfDownloadIsThrownAway(t *testing.T) {
	pub, priv := keys(t)
	exe := []byte("the real new agent")
	g := &slowGitHub{fakeGitHub: signedRelease(t, priv, "1.9.1", exe)}
	c, installed := checker(t, g.server(t), pub, "1.9.0")
	part := filepath.Join(c.Dir, "lectio-agent-1.9.1.exe.part")
	_ = os.WriteFile(part, []byte("garbage!"), 0o600)

	if ok, err := c.CheckOnce(context.Background()); ok || err == nil {
		t.Fatal("a file that doesn't match its signature must not be installed")
	}
	if _, err := os.Stat(part); !os.IsNotExist(err) {
		t.Fatal("the bad half-download should be deleted")
	}
	if ok, err := c.CheckOnce(context.Background()); !ok || err != nil || (*installed)[0] != string(exe) {
		t.Fatalf("the next try should start over and succeed: ok=%v err=%v", ok, err)
	}
}

func TestOldHalfDownloadsAreRemoved(t *testing.T) {
	pub, priv := keys(t)
	g := &slowGitHub{fakeGitHub: signedRelease(t, priv, "1.9.1", []byte("new"))}
	c, _ := checker(t, g.server(t), pub, "1.9.0")
	old := filepath.Join(c.Dir, "lectio-agent-1.9.0.exe.part")
	_ = os.WriteFile(old, []byte("old"), 0o600)
	if _, err := c.CheckOnce(context.Background()); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(old); !os.IsNotExist(err) {
		t.Fatal("another version's half-download should be removed")
	}
}

func TestAFailedCheckIsRetriedSoon(t *testing.T) {
	var calls atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		http.Error(w, "down", http.StatusServiceUnavailable)
	}))
	t.Cleanup(srv.Close)
	c := &Checker{Version: "1.9.0", Repo: srv.URL, HTTP: srv.Client(), Dir: t.TempDir(), Log: quiet,
		First: time.Millisecond, Every: time.Hour, Retry: 20 * time.Millisecond}
	ctx, cancel := context.WithTimeout(context.Background(), 300*time.Millisecond)
	defer cancel()
	c.Run(ctx)
	if n := calls.Load(); n < 3 {
		t.Fatalf("a failing check should be retried after Retry, not Every: %d tries", n)
	}
}

func TestASuccessfulCheckWaitsTheFullInterval(t *testing.T) {
	pub, priv := keys(t)
	var calls atomic.Int32
	gh := signedRelease(t, priv, "1.9.0", []byte("same"))
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		gh.handle(w, r)
	}))
	t.Cleanup(srv.Close)
	c, _ := checker(t, srv, pub, "1.9.0")
	c.First, c.Every, c.Retry = time.Millisecond, time.Hour, 20*time.Millisecond
	ctx, cancel := context.WithTimeout(context.Background(), 300*time.Millisecond)
	defer cancel()
	c.Run(ctx)
	if n := calls.Load(); n != 1 {
		t.Fatalf("up to date: next check is Every away, got %d checks", n)
	}
}
