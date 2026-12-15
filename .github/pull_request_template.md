## What changed and why

## How I verified it

<!-- Tests added or run, and what you checked by hand. Say plainly what you could not verify. -->

## Checklist

- [ ] `ruff check .` and `python -m pytest -q` pass
- [ ] In `ui/`: `npm run typecheck && npm test` pass (if the interface changed)
- [ ] No secrets, keys or personal data in the code, tests or history
- [ ] Every new action on the computer goes through `app/safety/policy.py`
- [ ] Docs updated (and `.env.example` for a new setting)
