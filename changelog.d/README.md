# One file per change

A pull request describes its change in a new file here and leaves `CHANGELOG.md` alone, so two pull requests
never edit the same lines and never conflict over the changelog.

Name the file `<short-name>.<kind>.md`, where the kind is `added`, `changed`, `fixed`, `security` or `removed`:

```
changelog.d/ofx-statements.added.md
changelog.d/webhook-replays.fixed.md
```

Its text is the entry as it will stand in the changelog, beginning with `- `:

```
- **Bank statements in OFX and QFX.** The month-end close reads both: ...
```

`python scripts/changelog.py check` says whether the file is well formed, and `preview` shows the section the
next release would get. At a release the files are gathered into `CHANGELOG.md` and removed
(`docs/RELEASING.md`).
