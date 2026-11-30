// Command lectio-sign signs agent releases so installed agents accept them as
// automatic updates (package update).
//
//	lectio-sign -genkey <key file>                       make a new key pair (once)
//	lectio-sign -key <key file> -version 1.6.0 <exe>     write <exe>.sig
//
// The key file holds the PRIVATE key: keep it outside the project, back it
// up, and never share or commit it. Losing it means no more updates can be
// shipped; anyone who has it can push programs to every PC.
package main

import (
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"lectio/agent/internal/update"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "lectio-sign:", err)
		os.Exit(1)
	}
}

func run() error {
	genkey := flag.String("genkey", "", "write a new private key to this file and print the public key")
	keyFile := flag.String("key", "", "the private key file")
	version := flag.String("version", "", "the release version, e.g. 1.6.0")
	flag.Parse()

	if *genkey != "" {
		if _, err := os.Stat(*genkey); err == nil {
			return fmt.Errorf("%s already exists; refusing to overwrite a signing key", *genkey)
		}
		pub, priv, err := ed25519.GenerateKey(rand.Reader)
		if err != nil {
			return err
		}
		if err := os.MkdirAll(filepath.Dir(*genkey), 0o700); err != nil {
			return err
		}
		if err := os.WriteFile(*genkey, []byte(base64.StdEncoding.EncodeToString(priv.Seed())+"\n"), 0o600); err != nil {
			return err
		}
		fmt.Println("Private key written to", *genkey, "(back it up; never share it).")
		fmt.Println("Public key (goes in agent-go/internal/update/key.go):")
		fmt.Println(base64.StdEncoding.EncodeToString(pub))
		return nil
	}

	if *keyFile == "" || *version == "" || flag.NArg() != 1 {
		return errors.New("usage: lectio-sign -key <key file> -version <x.y.z> <lectio-agent.exe>")
	}
	raw, err := os.ReadFile(*keyFile)
	if err != nil {
		return err
	}
	seed, err := base64.StdEncoding.DecodeString(strings.TrimSpace(string(raw)))
	if err != nil || len(seed) != ed25519.SeedSize {
		return errors.New("the key file isn't a lectio-sign private key")
	}
	priv := ed25519.NewKeyFromSeed(seed)
	pub := priv.Public().(ed25519.PublicKey)
	if !pub.Equal(update.PublicKey) {
		return errors.New("this key doesn't match the public key built into the agent (internal/update/key.go)")
	}
	exe, err := os.ReadFile(flag.Arg(0))
	if err != nil {
		return err
	}
	signed := update.Sign(priv, *version, exe)
	if err := update.Verify(update.PublicKey, signed, *version); err != nil {
		return err
	}
	out, _ := json.MarshalIndent(signed, "", "  ")
	sigPath := flag.Arg(0) + ".sig"
	if err := os.WriteFile(sigPath, append(out, '\n'), 0o644); err != nil {
		return err
	}
	fmt.Println("Signed", *version, "->", sigPath)
	fmt.Println("SHA-256:", signed.SHA256)
	return nil
}
