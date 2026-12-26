- **The engine's tests run on Windows in CI.** A new job in `build.yml` runs the whole suite on Windows for every push to
  `main` and every pull request, and its summary counts the tests skipped there and gives their reasons.
  `docs/TESTING.md` says what runs where.
