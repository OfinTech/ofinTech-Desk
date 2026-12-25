- **The changelog is written one file per change.** A pull request adds a file to `changelog.d/` and leaves
  `CHANGELOG.md` alone, so two pull requests no longer conflict over it; a release gathers the files
  (`python scripts/changelog.py release <version>`). CI checks the files and refuses an edit to `CHANGELOG.md`
  outside a release branch.
