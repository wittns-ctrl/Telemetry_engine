// Package update keeps the agent current by itself.
//
// Every few hours it asks GitHub which release the "latest" download link
// points at (agent-vX.Y.Z). When that version is newer than this one it
// fetches the release's signature file, lectio-agent.exe.sig, and checks it
// was made with Lectio's private signing key for exactly that version and
// file (SHA-256). Only then does it download lectio-agent.exe, check its
// SHA-256, hand it to Install (which swaps it in) and call Restart.
//
// Slow or patchy connections are expected: the download has no overall time
// limit, only a stall limit (no data for a few minutes), and what has arrived
// is kept in the update folder so the next try carries on from there. A
// failed check is tried again after half an hour, not after the full 6 hours.
//
// Nothing unsigned, tampered with, or older than the running version is ever
// installed, even if GitHub, the website or the release page were taken
// over: the private key never leaves the publisher's PC.
package update

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

// Repo is where releases are published (overridable at build time).
var Repo = "https://github.com/wittns-ctrl/Telemetry_engine"

const (
	Asset        = "lectio-agent.exe"
	SigAsset     = Asset + ".sig"
	maxExeBytes  = 64 << 20
	maxSigBytes  = 4 << 10
	DefaultEvery = 6 * time.Hour
	DefaultFirst = 3 * time.Minute
	DefaultRetry = 30 * time.Minute // after a failed check
	DefaultStall = 3 * time.Minute  // give up a download that sends nothing for this long
	smallTimeout = 2 * time.Minute  // the latest-version lookup and the signature file
)

// Signed is the content of lectio-agent.exe.sig.
type Signed struct {
	Version   string `json:"version"`
	SHA256    string `json:"sha256"`    // hex, of lectio-agent.exe
	Signature string `json:"signature"` // base64 Ed25519 signature of Message(version, sha256)
}

// Message is what the publisher signs: the version and the file's hash, so a
// signature can't be reused for another file or to roll PCs back.
func Message(version, sha256hex string) []byte {
	return []byte("lectio-agent update\n" + version + "\n" + strings.ToLower(sha256hex) + "\n")
}

// Sign makes the signature file's content for a release (used by lectio-sign).
func Sign(key ed25519.PrivateKey, version string, exe []byte) Signed {
	sum := sha256.Sum256(exe)
	h := hex.EncodeToString(sum[:])
	return Signed{Version: version, SHA256: h, Signature: base64.StdEncoding.EncodeToString(ed25519.Sign(key, Message(version, h)))}
}

// Verify checks a signature file against the public key and the expected version.
func Verify(pub ed25519.PublicKey, s Signed, version string) error {
	if s.Version != version {
		return fmt.Errorf("signature is for version %q, not %q", s.Version, version)
	}
	if len(s.SHA256) != 64 {
		return errors.New("signature has no valid SHA-256")
	}
	sig, err := base64.StdEncoding.DecodeString(s.Signature)
	if err != nil || len(sig) != ed25519.SignatureSize {
		return errors.New("signature is malformed")
	}
	if !ed25519.Verify(pub, Message(s.Version, s.SHA256), sig) {
		return errors.New("signature doesn't match Lectio's signing key")
	}
	return nil
}

// ------------------------------------------------------------------ versions

var tagVersion = regexp.MustCompile(`/download/agent-v(\d+\.\d+\.\d+)/`)

func parse(v string) ([3]int, bool) {
	var out [3]int
	parts := strings.Split(strings.TrimPrefix(v, "v"), ".")
	if len(parts) != 3 {
		return out, false
	}
	for i, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 {
			return out, false
		}
		out[i] = n
	}
	return out, true
}

// Newer reports whether candidate is a higher version than current. A
// development build ("dev") never updates itself.
func Newer(candidate, current string) bool {
	a, ok1 := parse(candidate)
	b, ok2 := parse(current)
	if !ok1 || !ok2 {
		return false
	}
	for i := 0; i < 3; i++ {
		if a[i] != b[i] {
			return a[i] > b[i]
		}
	}
	return false
}

// ------------------------------------------------------------------ checker

type Checker struct {
	Version   string            // the running agent's version
	PublicKey ed25519.PublicKey // Lectio's release signing key
	Repo      string            // default: Repo
	Dir       string            // where downloads are kept until installed (admin-only)
	HTTP      *http.Client
	// Install puts the verified new program in place of the running one.
	Install func(newExe string) error
	// Restart is called after Install succeeds, to start the new version.
	Restart func()
	Log     *slog.Logger
	Every   time.Duration // default 6 h
	First   time.Duration // first check after start, default 3 min
	Retry   time.Duration // after a failed check, default 30 min
	Stall   time.Duration // a download that sends nothing for this long is dropped (and resumed later), default 3 min
}

func (c *Checker) repo() string {
	if c.Repo != "" {
		return strings.TrimRight(c.Repo, "/")
	}
	return Repo
}

func (c *Checker) client() *http.Client {
	if c.HTTP != nil {
		return c.HTTP
	}
	// No overall timeout: a slow connection may need hours for the program.
	// Connecting, the TLS handshake and the first response byte are bounded;
	// the body is guarded by the stall limit instead (see download).
	return &http.Client{Transport: &http.Transport{
		Proxy:                 http.ProxyFromEnvironment,
		DialContext:           (&net.Dialer{Timeout: 30 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		TLSHandshakeTimeout:   30 * time.Second,
		ResponseHeaderTimeout: time.Minute,
		ForceAttemptHTTP2:     true,
		IdleConnTimeout:       90 * time.Second,
	}}
}

func (c *Checker) stall() time.Duration {
	if c.Stall > 0 {
		return c.Stall
	}
	return DefaultStall
}

// Run checks after First, then every Every, until ctx ends or an update is installed.
func (c *Checker) Run(ctx context.Context) {
	wait := c.First
	if wait <= 0 {
		wait = DefaultFirst
	}
	every := c.Every
	if every <= 0 {
		every = DefaultEvery
	}
	retry := c.Retry
	if retry <= 0 {
		retry = DefaultRetry
	}
	for {
		select {
		case <-ctx.Done():
			return
		case <-time.After(wait):
		}
		installed, err := c.CheckOnce(ctx)
		if installed {
			if c.Restart != nil {
				c.Restart()
			}
			return
		}
		wait = every
		if err != nil && ctx.Err() == nil {
			wait = retry // offline, asleep or a dropped download: try again soon
			c.Log.Warn("update check failed; will try again", "error", err, "in", retry.String())
		}
	}
}

// Latest asks GitHub which version the latest-release download points at.
func (c *Checker) Latest(ctx context.Context) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, smallTimeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodHead, c.repo()+"/releases/latest/download/"+Asset, nil)
	if err != nil {
		return "", err
	}
	noFollow := *c.client()
	noFollow.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	resp, err := noFollow.Do(req)
	if err != nil {
		return "", err
	}
	resp.Body.Close()
	m := tagVersion.FindStringSubmatch(resp.Header.Get("Location"))
	if m == nil {
		return "", fmt.Errorf("couldn't tell the latest version (HTTP %d)", resp.StatusCode)
	}
	return m[1], nil
}

// CheckOnce installs the latest release if it's newer and properly signed.
// installed=true means Install succeeded and the agent should restart.
func (c *Checker) CheckOnce(ctx context.Context) (installed bool, err error) {
	latest, err := c.Latest(ctx)
	if err != nil {
		return false, err
	}
	if !Newer(latest, c.Version) {
		c.Log.Debug("agent is up to date", "version", c.Version, "latest", latest)
		return false, nil
	}
	if Blocked(c.Dir, latest) {
		c.Log.Debug("skipping a version that failed to run here before", "version", latest)
		return false, nil
	}
	base := fmt.Sprintf("%s/releases/download/agent-v%s/", c.repo(), latest)

	sigCtx, cancel := context.WithTimeout(ctx, smallTimeout)
	raw, err := c.get(sigCtx, base+SigAsset, maxSigBytes)
	cancel()
	if err != nil {
		return false, fmt.Errorf("fetching the signature of %s: %w", latest, err)
	}
	var signed Signed
	if err := json.Unmarshal(raw, &signed); err != nil {
		return false, fmt.Errorf("signature of %s is unreadable: %w", latest, err)
	}
	if err := Verify(c.PublicKey, signed, latest); err != nil {
		return false, fmt.Errorf("refusing %s: %w", latest, err)
	}

	if err := os.MkdirAll(c.Dir, 0o700); err != nil {
		return false, err
	}
	path := filepath.Join(c.Dir, "lectio-agent-"+latest+".exe")
	part := path + ".part"
	removeOtherParts(c.Dir, part)
	if err := c.download(ctx, base+Asset, part); err != nil {
		return false, fmt.Errorf("downloading %s: %w", latest, err)
	}
	exe, err := os.ReadFile(part)
	if err != nil {
		return false, err
	}
	sum := sha256.Sum256(exe)
	if !strings.EqualFold(hex.EncodeToString(sum[:]), signed.SHA256) {
		_ = os.Remove(part) // start again from nothing next time
		return false, fmt.Errorf("refusing %s: the downloaded file doesn't match its signature", latest)
	}
	_ = os.Remove(path)
	if err := os.Rename(part, path); err != nil {
		return false, err
	}
	c.Log.Info("installing agent update", "from", c.Version, "to", latest)
	if err := c.Install(path); err != nil {
		_ = os.Remove(path)
		return false, fmt.Errorf("installing %s: %w", latest, err)
	}
	writeMarker(c.Dir, c.Version, latest) // the new version announces itself
	startProbation(c.Dir, latest)         // and must prove it runs (Starting, Healthy)
	return true, nil
}

func (c *Checker) get(ctx context.Context, url string, limit int64) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	resp, err := c.client().Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > limit {
		return nil, errors.New("file is larger than expected")
	}
	return data, nil
}

// download fetches url into part, carrying on from whatever part already
// holds (an earlier, interrupted try). It has no overall time limit; it gives
// up only when no data arrives for the stall limit, keeping what it has.
func (c *Checker) download(ctx context.Context, url, part string) error {
	have := int64(0)
	if fi, err := os.Stat(part); err == nil {
		have = fi.Size()
	}
	if have > maxExeBytes {
		_ = os.Remove(part)
		have = 0
	}

	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	var stalled atomic.Bool
	watchdog := time.AfterFunc(c.stall(), func() { stalled.Store(true); cancel() })
	defer watchdog.Stop()

	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return err
	}
	if have > 0 {
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-", have))
	}
	resp, err := c.client().Do(req)
	if err != nil {
		if stalled.Load() {
			return errors.New("no data arrived for " + c.stall().String())
		}
		return err
	}
	defer resp.Body.Close()

	flags := os.O_CREATE | os.O_WRONLY
	switch {
	case have > 0 && resp.StatusCode == http.StatusPartialContent:
		flags |= os.O_APPEND
	case resp.StatusCode == http.StatusOK:
		flags |= os.O_TRUNC // the server sent the whole file: start over
		have = 0
	case have > 0 && resp.StatusCode == http.StatusRequestedRangeNotSatisfiable:
		return nil // already complete; the hash check decides
	default:
		return fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	f, err := os.OpenFile(part, flags, 0o700)
	if err != nil {
		return err
	}
	defer f.Close()

	buf := make([]byte, 32<<10)
	for {
		n, rerr := resp.Body.Read(buf)
		if n > 0 {
			watchdog.Reset(c.stall())
			if have += int64(n); have > maxExeBytes {
				f.Close()
				_ = os.Remove(part)
				return errors.New("file is larger than expected")
			}
			if _, err := f.Write(buf[:n]); err != nil {
				return err
			}
		}
		if rerr == io.EOF {
			return nil
		}
		if rerr != nil {
			if stalled.Load() {
				return fmt.Errorf("no data arrived for %s (kept %d bytes to carry on from)", c.stall(), have)
			}
			return rerr
		}
	}
}

// removeOtherParts deletes half-downloaded files of other versions.
func removeOtherParts(dir, keep string) {
	old, _ := filepath.Glob(filepath.Join(dir, "*.part"))
	for _, p := range old {
		if p != keep {
			_ = os.Remove(p)
		}
	}
}

// ------------------------------------------------------------------ "you were updated"

const markerFile = "updated.json"

type marker struct {
	From string `json:"from"`
	To   string `json:"to"`
}

// writeMarker records an installed update, so the new version can say so
// once it runs (JustUpdated).
func writeMarker(dir, from, to string) {
	data, _ := json.Marshal(marker{From: from, To: to})
	_ = os.WriteFile(filepath.Join(dir, markerFile), data, 0o600)
}

// JustUpdated reports, once, that this version was installed by an
// automatic update (and from which version). The record is then removed.
func JustUpdated(dir, current string) (from string, ok bool) {
	path := filepath.Join(dir, markerFile)
	data, err := os.ReadFile(path)
	if err != nil {
		return "", false
	}
	_ = os.Remove(path)
	var m marker
	if json.Unmarshal(data, &m) != nil || m.To != current {
		return "", false // left over from an update that didn't take
	}
	return m.From, true
}
