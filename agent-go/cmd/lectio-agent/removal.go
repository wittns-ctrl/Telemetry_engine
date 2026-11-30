package main

import (
	"bufio"
	"context"
	"fmt"
	"log/slog"
	"strings"
	"time"

	"lectio/agent/internal/api"
	"lectio/agent/internal/config"
	"lectio/agent/internal/fixes"
)

// Removing the PC from both sides (app/services/device_removal.py):
//
//   - the owner removed it on the website: the server answers this PC's key
//     with 410, the agent stops and asks the person at the PC whether to
//     uninstall itself. Yes: it uninstalls. No (or nobody answers): it stays
//     installed but idle until it is linked again.
//   - "lectio-agent uninstall" asks whether to remove the PC from the account
//     too, and tells the server.

// askOnPC is a Yes/No box on the signed-in person's screen (No is the default).
var askOnPC = fixes.AskOnPC

func removedText(name string) string {
	if name == "" {
		name = "This PC"
	}
	return fmt.Sprintf("%s was removed from its Lectio account on the Lectio website, so Lectio no longer "+
		"receives its readings.\n\nUninstall the Lectio agent from this PC now?\n\n"+
		"Yes: remove Lectio from this PC.\nNo: keep it installed but switched off "+
		"(run \"lectio-agent setup\" to add this PC to an account again).", name)
}

// afterRemoval runs once the agent has stopped because the PC was removed.
func afterRemoval(cfg config.Config, dir string, log *slog.Logger) error {
	cfg.RemovedFromAccount = true
	if err := cfg.Save(dir); err != nil {
		log.Error("couldn't record that this PC was removed", "error", err)
	}
	log.Warn("this PC was removed from its Lectio account on the website; asking whether to uninstall")
	if !askOnPC("this PC was removed from your account", removedText(cfg.DeviceName)) {
		log.Info("the agent stays installed but idle until this PC is linked again")
		return nil
	}
	log.Info("uninstalling the agent, as the person at the PC agreed")
	if err := uninstallInBackground(); err != nil {
		log.Error("couldn't start the uninstall", "error", err)
		return err
	}
	return nil
}

// offerAccountRemoval is asked by "lectio-agent uninstall": also remove this
// PC from the Lectio account? Errors are reported but don't stop the uninstall.
func offerAccountRemoval(cfg config.Config, in *bufio.Reader) {
	if !cfg.Linked() || cfg.RemovedFromAccount {
		return
	}
	fmt.Fprintf(out, "Also remove '%s' from your Lectio account? Its readings, alerts and fix history are deleted. [Y/n]: ", cfg.DeviceName)
	answer, _ := in.ReadString('\n')
	answer = strings.ToLower(strings.TrimSpace(answer))
	if answer != "" && answer != "y" && answer != "yes" {
		fmt.Fprintln(out, "Kept on your account; remove it from My PCs on the website whenever you like.")
		return
	}
	key, err := cfg.DeviceKey()
	if err != nil {
		fmt.Fprintln(out, "Couldn't read this PC's key, so it wasn't removed from your account:", err)
		return
	}
	client := api.New(cfg.APIURL, version, 20*time.Second)
	client.SetDeviceKey(key)
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	switch err := client.RemoveThisPC(ctx); err {
	case nil:
		fmt.Fprintln(out, "Removed from your Lectio account.")
	case api.ErrRemoved, api.ErrUnauthorized:
		fmt.Fprintln(out, "It was already gone from your Lectio account.")
	default:
		fmt.Fprintln(out, "Couldn't reach Lectio to remove it from your account (remove it from My PCs on the website):", err)
	}
}

// keepIdle: the PC was removed and the person kept the agent; don't run.
func keepIdle(cfg config.Config, log *slog.Logger) bool {
	if !cfg.RemovedFromAccount {
		return false
	}
	log.Info("this PC was removed from its Lectio account; not sending anything (run: lectio-agent setup)")
	return true
}

