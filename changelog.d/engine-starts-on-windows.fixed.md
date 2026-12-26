- **The desktop app on Windows.** The engine imported a module that Windows does not have and stopped before it was
  ready, so the app could not open. Behind that, no time zone was known, so a workspace could not be created, and
  files kept on the computer were listed under names that could not be read back. All three work now, and CI starts
  each system's bundled engine before packaging it. On macOS the engine's memory metric was 1,024 times too high.
