---
name: release
description: Test the chess app and publish a new version of the Mac and Windows downloads. Use when changes are ready to go out to the user.
---

# Release a new version

1. Read `MISTAKES.md`. Add anything major that went wrong since the last release.
2. Run all tests: `.venv/bin/python -m pytest -q -n auto`. Fix what fails, never skip it.
3. Look at the result, not only at the tests: render every window that changed (offscreen Qt,
   twice the size) and look at the pictures. Glass and focus only show on a real Mac, so push the
   change to the branch `try-live` first and look at the pictures its run uploads.
4. If a network (`*.onnx`) changed: it must read more than the old one on pieces, boards or fonts
   it was never trained on, and never more wrongly.
5. If a speed-up changed code: compare old and new answers on the same pictures; none may differ.
6. Update `README.md`, `CLAUDE.md` and the pictures in `docs/`.
7. Raise `__version__` in `chess_recorder/__init__.py`, commit and push to `main`. Without
   `[skip ci]` in the message GitHub tests on a Mac and on Windows, builds both downloads and publishes them.
8. Watch the run until the release is out: `gh run list --branch main`. "Not acquired" means no Mac
   was free: run the failed jobs again.
9. Download the `.dmg` and the `.exe` from the release and compare their checksums with the release page.
10. Tell the user in plain words what changed, give the install line, and say that macOS asks for
    both permissions again.
