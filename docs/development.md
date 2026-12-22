# Developing InvoiceCloud

## Architecture

Use Python 3.12 and a virtual environment. Keep dependencies minimal and pin verified direct dependencies in `requirements.txt`.

Keep FastAPI routes thin. Validate data with Pydantic models, calculate monetary amounts with Decimal in the service layer and isolate S3 operations in the storage adapter. See the [storage architecture](storage-architecture.md).

Use Jinja2, CSS and vanilla JavaScript for the client. Use portable paths on macOS and Ubuntu and support Windows browsers. Choose descriptive names and explain non-obvious logic.

## Development workflow

- Work only on `main` in the existing checkout. Check status and fetch first. Use `git pull --ff-only` when behind. Stop for unexpected changes or divergence.
- Keep the repository private. Do not create branches, worktrees or pull requests. Never force push or rewrite history.
- Run `python -m pytest` before committing. Resolve failures first. Keep tests independent of live AWS resources. Check UI changes at desktop and mobile sizes.
- Update documentation to distinguish implemented features from plans. Review staged changes and exclude secrets, generated data and unapproved assessment evidence.
- Commit and push each successfully completed phase to `origin/main`. Use meaningful commit messages, preferably under 40 characters.
