- **`agent sign` and `agent verify` on the engine's command line.** `python -m desk_engine agent sign <file> --key
  <private key>` signs an agent file over the bytes a Desk checks, so a publisher no longer copies Python out of the
  documentation to get them right. It never prints or writes the private key and refuses a key file that other people
  can read. `agent verify <file> [--publisher-key <key>]` prints whether a Desk would find the file verified,
  untrusted, invalid or unsigned, and why, and exits 0 only when it is verified (#249).
