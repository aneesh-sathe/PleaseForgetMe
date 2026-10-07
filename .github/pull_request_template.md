## What and why

Closes #

## How it was verified
- [ ] `uv run ruff check . && uv run ruff format --check .`
- [ ] `uv run pyright`
- [ ] `uv run pytest -m "not docker"`
- [ ] Docker/integration checks run locally (if relevant):

## Checklist
- [ ] Matches the linked SPEC section; ADR added if behavior or a decision changed
- [ ] No paid API calls in tests or default code paths
- [ ] `CLAUDE.md` updated if a durable pitfall or command was learned
