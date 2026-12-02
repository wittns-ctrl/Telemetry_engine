//go:build windows

package fixes

import (
	"strings"
	"testing"
)

func TestRunAIScriptForReal(t *testing.T) {
	out, err := runAIScript("$n = (Get-Process | Measure-Object).Count\nWrite-Output 'Processes running:'\nWrite-Output $n")
	if err != nil || !strings.Contains(out, "Processes running:") {
		t.Fatalf("a harmless script should run: %q %v", out, err)
	}
	// A failed step doesn't stop the rest; it's reported with the result.
	out, err = runAIScript("Get-Item -Path 'C:/no/such/place/xyz-test'\nWrite-Output 'Carried on'")
	if err != nil || !strings.Contains(out, "Carried on") || !strings.Contains(out, "Some steps didn't work") {
		t.Fatalf("a failed step should be reported, not stop the script: %q %v", out, err)
	}
	if _, err := runAIScript("Start-Process notepad"); err == nil || !strings.Contains(err.Error(), "refused") {
		t.Fatalf("a refused script must never run: %v", err)
	}
	// Closing a program that isn't running: reported, nothing else happens.
	out, err = runAIScript("Stop-Process -Name 'zz-test-no-such-program' -Force\nWrite-Output 'Checked'")
	if err != nil || !strings.Contains(out, "Checked") {
		t.Fatalf("closing a program that isn't open should still finish: %q %v", out, err)
	}
}

func TestAIScriptWarnings(t *testing.T) {
	q := aiScriptQuestion(map[string]any{"summary": "Free memory", "script": "Stop-Process -Name 'chrome' -Force"})
	if !strings.HasPrefix(q, "WARNING: this closes chrome.") {
		t.Fatalf("the PC must warn first that a program will be closed: %q", q)
	}
	q = aiScriptQuestion(map[string]any{"summary": "Free space", "script": "Clear-OldTempFiles\nClear-RecycleBins"})
	if !strings.Contains(q, "empties the Recycle Bin") {
		t.Fatalf("the PC must warn that the Recycle Bin is emptied: %q", q)
	}
	if q := aiScriptQuestion(map[string]any{"summary": "Look", "script": "Get-Date"}); strings.Contains(q, "WARNING") {
		t.Fatalf("no warning for a harmless script: %q", q)
	}
}
