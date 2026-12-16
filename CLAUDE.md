# Morphbench contributor guidance

Read [AGENTS.md](AGENTS.md), the [user guide](application/src/README.md), and the complete
[architecture and editing contract](application/src/CLAUDE.md) before changing a module.
Its README and module docstring explain the local boundary.

Production source and authored resources live in `application/src/`; tests and reusable fixtures
live in `application/tests/`. Use `application/src/mb.py` for CLI and `release-build/release.py` for packaging. Run `python application/tests/run.py` from the checkout root. Generated output belongs in
ignored `target/` or an explicitly configured external directory.

Released source belongs on `main`; unfinished work continues on `develop`.
The source-tree migration does not enable Physics or Body Slots, change SDK/API contracts,
or change the installed `root/Morphbench/{launcher,app,plugins}` layout.
