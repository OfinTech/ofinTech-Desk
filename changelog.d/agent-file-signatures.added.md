- **An agent file can be signed, and the Desk says what the signature comes to.** A file may carry an Ed25519
  `signature` over what it says. The catalog and "Start from a file" show *Signed by {publisher}* only when the
  signature is that of a key the operator set for that publisher in `DESK_STUDIO_TRUSTED_PUBLISHERS`. A file signed
  with a key the Desk does not hold is shown as signed with a key it does not trust, and a file changed after it
  was signed, or signed by somebody else under a trusted publisher's name, is shown as failing its check. A
  signature gives a file no ability and no permission. A key in the setting that is not an Ed25519 public key
  stops the engine at its start, naming the publisher. How to sign a file:
  `docs/agent-studio/07-agent-configuration-schema.md`, "Signing an agent file". Thanks to @devsumaiyask (#134).
