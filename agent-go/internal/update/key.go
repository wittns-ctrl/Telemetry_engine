package update

import (
	"crypto/ed25519"
	"encoding/base64"
)

// publicKeyBase64 is the public half of Lectio's release signing key. Agents
// install an update only if its lectio-agent.exe.sig was made with the
// matching private key, which stays on the publisher's PC (see
// docs/agent-release.md). Changing this key means existing agents can no
// longer update themselves.
const publicKeyBase64 = "Xiv/AaoCaQKwYIbCwKNdXH1gl9ENXFiIunzjEaxwvlc="

// PublicKey is Lectio's release signing key.
var PublicKey = mustKey(publicKeyBase64)

func mustKey(s string) ed25519.PublicKey {
	b, err := base64.StdEncoding.DecodeString(s)
	if err != nil || len(b) != ed25519.PublicKeySize {
		panic("update: bad public key")
	}
	return ed25519.PublicKey(b)
}
