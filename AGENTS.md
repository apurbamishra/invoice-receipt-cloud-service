# InvoiceCloud development conventions

- Work in the existing checkout on `main`. Keep GitHub private. Do not create branches, worktrees or pull requests.
- Check status and fetch before editing. Fast-forward with `git pull --ff-only` when needed. Preserve existing work and stop for unexpected changes or divergence.
- Review and stage only relevant files. Make meaningful commits, preferably under 40 characters, and push regularly to `origin/main`. Never force push or rewrite history.
- Use the existing Python 3.12 `.venv`. Keep direct dependencies minimal and pin verified versions in `requirements.txt`.
- Keep FastAPI routes, templates, CSS and vanilla JavaScript modular. Use descriptive names and explain non-obvious logic. Use portable paths for macOS and Ubuntu and support Windows browsers.
- Run `python -m pytest` in the activated environment. Verify UI changes at desktop and mobile sizes. Keep local checks independent of live AWS resources. Never commit secrets or generated data.
- Keep the README and architecture notes accurate. Separate completed features from plans and respect the current phase boundaries.
- Preserve browser screenshots outside the repository in `~/InvoiceCloud-Evidence/Phase-NN/` using the zero-padded phase number. Keep original PNGs and filenames. Only add assessment screenshots to Git after the user selects them and requests it.
