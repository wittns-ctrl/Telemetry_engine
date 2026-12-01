package update

import (
	"context"
	"testing"
)

func TestAVersionThatKeepsFailingIsRolledBack(t *testing.T) {
	dir := t.TempDir()
	startProbation(dir, "1.7.1")
	for i := 1; i <= MaxFailedStarts; i++ {
		if Starting(dir, "1.7.1") {
			t.Fatalf("rolled back after only %d starts", i)
		}
	}
	if !Starting(dir, "1.7.1") {
		t.Fatal("not rolled back after failing to start repeatedly")
	}
	if Starting(dir, "1.7.1") {
		t.Fatal("probation must end with the roll-back")
	}
}

func TestAHealthyVersionIsKept(t *testing.T) {
	dir := t.TempDir()
	startProbation(dir, "1.7.1")
	Starting(dir, "1.7.1")
	Healthy(dir)
	for i := 0; i < MaxFailedStarts+2; i++ {
		if Starting(dir, "1.7.1") {
			t.Fatal("a version that ran fine was rolled back after normal restarts")
		}
	}
}

func TestOnlyTheVersionOnProbationCounts(t *testing.T) {
	dir := t.TempDir()
	startProbation(dir, "1.7.1")
	for i := 0; i < MaxFailedStarts+2; i++ {
		if Starting(dir, "1.7.0") {
			t.Fatal("the previous version must never be rolled back")
		}
	}
}

func TestABlockedVersionIsNeverInstalledAgain(t *testing.T) {
	pub, priv := keys(t)
	gh := signedRelease(t, priv, "1.7.1", []byte("broken agent"))
	c, installed := checker(t, gh.server(t), pub, "1.7.0")
	Block(c.Dir, "1.7.1")
	if ok, err := c.CheckOnce(context.Background()); ok || err != nil || len(*installed) != 0 {
		t.Fatalf("blocked version installed: ok=%v err=%v", ok, err)
	}
	// A newer fixed release is installed as usual.
	gh2 := signedRelease(t, priv, "1.7.2", []byte("fixed agent"))
	c2, installed2 := checker(t, gh2.server(t), pub, "1.7.0")
	c2.Dir = c.Dir
	if ok, err := c2.CheckOnce(context.Background()); !ok || err != nil || len(*installed2) != 1 {
		t.Fatalf("fixed version not installed: ok=%v err=%v", ok, err)
	}
}
