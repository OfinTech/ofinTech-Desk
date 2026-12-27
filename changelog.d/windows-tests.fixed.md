- **The engine's tests pass on Windows.** Eleven failed there because of the tests themselves: databases still open when
  their folder was deleted, file modes that Windows does not keep, and sample files whose line endings Git changed on
  checkout. The two checks of file modes are skipped on Windows, with the reason.
