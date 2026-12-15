//go:build windows

package apps

import (
	"errors"
	"strings"

	"golang.org/x/sys/windows/registry"
)

const uninstallKey = `Software\Microsoft\Windows\CurrentVersion\Uninstall`

// Installed reads every app Windows records as installed: for all users (both
// the 64- and 32-bit lists) and for each signed-in user. The agent runs as a
// service, so "current user" would be the service account: each user's own
// list is read from HKEY_USERS instead.
func Installed() ([]Raw, error) {
	var out []Raw
	var errs []error
	read := func(root registry.Key, path string, view uint32) {
		list, err := readList(root, path, view)
		if err != nil && !errors.Is(err, registry.ErrNotExist) {
			errs = append(errs, err)
		}
		out = append(out, list...)
	}
	read(registry.LOCAL_MACHINE, uninstallKey, registry.WOW64_64KEY)
	read(registry.LOCAL_MACHINE, uninstallKey, registry.WOW64_32KEY)
	if users, err := registry.OpenKey(registry.USERS, "", registry.ENUMERATE_SUB_KEYS); err == nil {
		sids, _ := users.ReadSubKeyNames(-1)
		users.Close()
		for _, sid := range sids {
			// Real people's accounts (S-1-5-21-…), not their _Classes halves.
			if strings.HasPrefix(sid, "S-1-5-21-") && !strings.HasSuffix(sid, "_Classes") {
				read(registry.USERS, sid+`\`+uninstallKey, 0)
			}
		}
	}
	if len(out) == 0 && len(errs) > 0 {
		return nil, errs[0]
	}
	return out, nil
}

func readList(root registry.Key, path string, view uint32) ([]Raw, error) {
	k, err := registry.OpenKey(root, path, registry.ENUMERATE_SUB_KEYS|registry.QUERY_VALUE|view)
	if err != nil {
		return nil, err
	}
	defer k.Close()
	names, err := k.ReadSubKeyNames(-1)
	if err != nil {
		return nil, err
	}
	out := make([]Raw, 0, len(names))
	for _, name := range names {
		sub, err := registry.OpenKey(k, name, registry.QUERY_VALUE|view)
		if err != nil {
			continue
		}
		r := Raw{
			Name:        str(sub, "DisplayName"),
			Publisher:   str(sub, "Publisher"),
			InstallDate: str(sub, "InstallDate"),
			Parent:      str(sub, "ParentKeyName"),
			ReleaseType: str(sub, "ReleaseType"),
		}
		if v, _, err := sub.GetIntegerValue("EstimatedSize"); err == nil {
			r.SizeKB = v
		}
		if v, _, err := sub.GetIntegerValue("SystemComponent"); err == nil && v == 1 {
			r.System = true
		}
		sub.Close()
		out = append(out, r)
	}
	return out, nil
}

func str(k registry.Key, name string) string {
	v, _, err := k.GetStringValue(name)
	if err != nil {
		return ""
	}
	return v
}
