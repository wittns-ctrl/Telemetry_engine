//go:build windows

package fixes

import (
	"bytes"
	"context"
	"encoding/base64"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unicode/utf16"

	"golang.org/x/sys/windows"

	"lectio/agent/internal/scriptcheck"
)

const (
	aiScriptTimeout = 5 * time.Minute
	aiOutputLimit   = 900
)

// Lectio's own lines around the AI's script (not part of what's checked).
// Before it: carry on after a failed step (each problem is reported), no
// progress bars, UTF-8 output, and the two cleanup helpers the rules allow.
// The script runs as SYSTEM, so the helpers cover every user's folders, not
// just the system account's.
const aiPrelude = `$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
function Clear-OldTempFiles {
  $cut = (Get-Date).AddDays(-1)
  $dirs = @(Join-Path $env:SystemRoot 'Temp')
  $users = Join-Path $env:SystemDrive 'Users'
  foreach ($u in (Get-ChildItem $users -Directory -Force -ErrorAction Ignore)) { $dirs += Join-Path $u.FullName 'AppData\Local\Temp' }
  $n = 0; $bytes = 0
  foreach ($d in $dirs) {
    if (-not (Test-Path -LiteralPath $d -ErrorAction Ignore)) { continue }
    foreach ($f in (Get-ChildItem -LiteralPath $d -Recurse -File -Force -ErrorAction Ignore)) {
      if ($f.LastWriteTime -ge $cut) { continue }
      $len = $f.Length
      try { Remove-Item -LiteralPath $f.FullName -Force -ErrorAction Stop; $n++; $bytes += $len } catch { }
    }
  }
  Write-Output ('Removed {0} temporary files older than a day, freeing {1:N0} MB (files in use were left alone).' -f $n, ($bytes / 1MB))
}
function Clear-RecycleBins {
  $n = 0; $bytes = 0
  foreach ($v in (Get-PSDrive -PSProvider FileSystem -ErrorAction Ignore)) {
    $bin = Join-Path $v.Root '$Recycle.Bin'
    foreach ($owner in (Get-ChildItem -LiteralPath $bin -Directory -Force -ErrorAction Ignore)) {
      foreach ($item in (Get-ChildItem -LiteralPath $owner.FullName -Force -ErrorAction Ignore)) {
        if ($item.Name -eq 'desktop.ini') { continue }
        $size = (Get-ChildItem -LiteralPath $item.FullName -Recurse -File -Force -ErrorAction Ignore | Measure-Object Length -Sum).Sum
        if ($item.PSIsContainer -eq $false) { $size = $item.Length }
        try { Remove-Item -LiteralPath $item.FullName -Recurse -Force -ErrorAction Stop; $n++; $bytes += [double]$size } catch { }
      }
    }
  }
  Write-Output ('Emptied the Recycle Bins: {0} items, {1:N0} MB freed.' -f $n, ($bytes / 1MB))
}
`

// After it: a step that failed is reported, not treated as the whole script failing.
const aiEpilogue = "\nexit 0\n"

// runAIScript runs an approved, already-checked script with Windows PowerShell.
func runAIScript(script string) (string, error) {
	if r := scriptcheck.Check(script); !r.OK { // checked again right before running
		return "", fail("This PC refused the script: %s.", r.Reason)
	}
	ctx, cancel := context.WithTimeout(context.Background(), aiScriptTimeout)
	defer cancel()
	ps := filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	encoded := base64.StdEncoding.EncodeToString(utf16le(aiPrelude + script + aiEpilogue))
	cmd := exec.CommandContext(ctx, ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
		"-WindowStyle", "Hidden", "-EncodedCommand", encoded)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	var stdout, stderr bytes.Buffer
	cmd.Stdout, cmd.Stderr = &stdout, &stderr
	err := cmd.Run()
	out := strings.TrimSpace(stdout.String())
	problems := strings.TrimSpace(stderr.String())
	if ctx.Err() != nil {
		return shorten(out, aiOutputLimit), fail("The script took longer than 5 minutes and was stopped.")
	}
	if err != nil {
		text := strings.TrimSpace(out + "\n" + problems)
		return shorten(text, aiOutputLimit), fail("The script stopped with an error: %s", firstLine(problems, err.Error()))
	}
	return aiResult(out, problems), nil
}

// aiResult is what the owner reads: what the script said it did and, if some
// steps didn't work, the first of those problems.
func aiResult(out, problems string) string {
	text := out
	if text == "" {
		text = "The script finished."
	}
	if problems != "" {
		note := "Some steps didn't work: " + firstLine(problems, "an error")
		text = shorten(text, aiOutputLimit-len(note)-2) + "\n" + note
	}
	return shorten(text, aiOutputLimit)
}

func shorten(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n] + "…"
}

func utf16le(s string) []byte {
	units := utf16.Encode([]rune(s))
	b := make([]byte, len(units)*2)
	for i, u := range units {
		b[2*i], b[2*i+1] = byte(u), byte(u>>8)
	}
	return b
}
