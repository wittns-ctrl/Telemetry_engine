package update

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

var quiet = slog.New(slog.NewTextHandler(io.Discard, nil))

func TestNewer(t *testing.T) {
	cases := []struct {
		a, b string
		want bool
	}{
		{"1.6.0", "1.5.2", true}, {"1.5.10", "1.5.9", true}, {"2.0.0", "1.9.9", true},
		{"1.5.2", "1.5.2", false}, {"1.5.1", "1.5.2", false}, {"1.6.0", "dev", false}, {"x", "1.0.0", false},
	}
	for _, c := range cases {
		if got := Newer(c.a, c.b); got != c.want {
			t.Errorf("Newer(%q, %q) = %v", c.a, c.b, got)
		}
	}
}

func TestTheBuiltInKeyIsValid(t *testing.T) {
	if len(PublicKey) != ed25519.PublicKeySize {
		t.Fatal("public key has the wrong size")
	}
}

// fakeGitHub serves a "latest" release like GitHub does.
type fakeGitHub struct {
	latest string
	exe    []byte
	sig    []byte
}

func (f *fakeGitHub) server(t *testing.T) *httptest.Server {
	s := httptest.NewServer(http.HandlerFunc(f.handle))
	t.Cleanup(s.Close)
	return s
}

func (f *fakeGitHub) handle(w http.ResponseWriter, r *http.Request) {
	switch {
	case r.URL.Path == "/releases/latest/download/"+Asset:
		w.Header().Set("Location", "https://example.invalid/r/releases/download/agent-v"+f.latest+"/"+Asset)
		w.WriteHeader(http.StatusFound)
	case strings.HasSuffix(r.URL.Path, "/agent-v"+f.latest+"/"+SigAsset):
		_, _ = w.Write(f.sig)
	case strings.HasSuffix(r.URL.Path, "/agent-v"+f.latest+"/"+Asset):
		_, _ = w.Write(f.exe)
	default:
		http.NotFound(w, r)
	}
}

func signedRelease(t *testing.T, key ed25519.PrivateKey, version string, exe []byte) *fakeGitHub {
	sig, _ := json.Marshal(Sign(key, version, exe))
	return &fakeGitHub{latest: version, exe: exe, sig: sig}
}

func checker(t *testing.T, srv *httptest.Server, pub ed25519.PublicKey, current string) (*Checker, *[]string) {
	var installed []string
	return &Checker{
		Version: current, PublicKey: pub, Repo: srv.URL, Dir: t.TempDir(), HTTP: srv.Client(), Log: quiet,
		Install: func(p string) error {
			data, _ := os.ReadFile(p)
			installed = append(installed, string(data))
			return nil
		},
	}, &installed
}

func keys(t *testing.T) (ed25519.PublicKey, ed25519.PrivateKey) {
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	return pub, priv
}

func TestInstallsANewerSignedRelease(t *testing.T) {
	pub, priv := keys(t)
	gh := signedRelease(t, priv, "1.6.0", []byte("new agent"))
	c, installed := checker(t, gh.server(t), pub, "1.5.2")
	ok, err := c.CheckOnce(context.Background())
	if err != nil || !ok {
		t.Fatalf("ok=%v err=%v", ok, err)
	}
	if len(*installed) != 1 || (*installed)[0] != "new agent" {
		t.Fatalf("installed %q", *installed)
	}
	if _, err := os.Stat(filepath.Join(c.Dir, "lectio-agent-1.6.0.exe")); err != nil {
		t.Fatal("the verified download should be handed to Install from the update folder")
	}
}

func TestNothingToDoWhenUpToDate(t *testing.T) {
	pub, priv := keys(t)
	gh := signedRelease(t, priv, "1.5.2", []byte("same"))
	c, installed := checker(t, gh.server(t), pub, "1.5.2")
	if ok, err := c.CheckOnce(context.Background()); ok || err != nil || len(*installed) != 0 {
		t.Fatalf("ok=%v err=%v installed=%d", ok, err, len(*installed))
	}
}

func TestRefusesATamperedFile(t *testing.T) {
	pub, priv := keys(t)
	gh := signedRelease(t, priv, "1.6.0", []byte("genuine"))
	gh.exe = []byte("malicious") // swapped after signing
	c, installed := checker(t, gh.server(t), pub, "1.5.2")
	if ok, err := c.CheckOnce(context.Background()); ok || err == nil || len(*installed) != 0 {
		t.Fatalf("tampered file accepted: ok=%v err=%v", ok, err)
	}
}

func TestRefusesAnotherKey(t *testing.T) {
	pub, _ := keys(t)
	_, attacker := keys(t)
	gh := signedRelease(t, attacker, "1.6.0", []byte("evil"))
	c, installed := checker(t, gh.server(t), pub, "1.5.2")
	if ok, err := c.CheckOnce(context.Background()); ok || err == nil || len(*installed) != 0 {
		t.Fatalf("file signed with another key accepted: ok=%v err=%v", ok, err)
	}
}

func TestRefusesAnOldSignatureUnderANewTag(t *testing.T) {
	// A genuine 1.5.0 file and signature re-published as "1.6.0" (a rollback).
	pub, priv := keys(t)
	gh := signedRelease(t, priv, "1.5.0", []byte("old agent"))
	gh.latest = "1.6.0"
	c, installed := checker(t, gh.server(t), pub, "1.5.2")
	if ok, err := c.CheckOnce(context.Background()); ok || err == nil || len(*installed) != 0 {
		t.Fatalf("rollback accepted: ok=%v err=%v", ok, err)
	}
}

func TestRefusesWithoutASignature(t *testing.T) {
	pub, _ := keys(t)
	gh := &fakeGitHub{latest: "1.6.0", exe: []byte("unsigned")}
	srv := gh.server(t)
	c, installed := checker(t, srv, pub, "1.5.2")
	gh.sig = []byte("not json")
	if ok, err := c.CheckOnce(context.Background()); ok || err == nil || len(*installed) != 0 {
		t.Fatalf("unsigned release accepted: ok=%v err=%v", ok, err)
	}
}

func TestTheNewVersionHearsItWasUpdatedOnce(t *testing.T) {
	pub, priv := keys(t)
	gh := signedRelease(t, priv, "1.6.1", []byte("next agent"))
	c, _ := checker(t, gh.server(t), pub, "1.6.0")
	if ok, err := c.CheckOnce(context.Background()); !ok || err != nil {
		t.Fatal(ok, err)
	}
	if _, ok := JustUpdated(c.Dir, "1.6.0"); ok {
		t.Fatal("the old version must not announce the update")
	}
	writeMarker(c.Dir, "1.6.0", "1.6.1") // JustUpdated removes the record either way
	from, ok := JustUpdated(c.Dir, "1.6.1")
	if !ok || from != "1.6.0" {
		t.Fatalf("from=%q ok=%v", from, ok)
	}
	if _, ok := JustUpdated(c.Dir, "1.6.1"); ok {
		t.Fatal("announced twice")
	}
}
