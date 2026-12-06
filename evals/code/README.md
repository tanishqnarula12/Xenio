# XENIO Code evals

A fixed set of 16 real tasks (8 standard, 8 hard), run the same way before and after a change, so "better" is a number.

```sh
.venv/bin/python -m app.code.evals run                          # the default model, all tasks
.venv/bin/python -m app.code.evals run --model nabh:glm-5-2 --tasks fix-pagination,habit-streak --repeat 3
.venv/bin/python -m app.code.evals compare results/A.json results/B.json
```

Each run writes `results/<time>-<label>.json` (every number) and `.md` (the table).

## The tasks

| Task | Kind of work |
|---|---|
| fix-pagination | fix a failing test (an off-by-one) |
| add-cli-flag | add a feature (`--lines`) and a test for it |
| rename-function | rename across files, imports and tests |
| habit-streak | implement from a spec (a past XENIO failure: the habit tracker) |
| js-slugify | fix a bug in JavaScript |
| one-page-site | build a small site (a past XENIO failure) |
| keyerror-fix | fix from an error message, without touching tests or data |
| todo-priority | a feature across several files, with backward compatibility |
| **hard:** misleading-report | the failing test points at the report; the bug is in the parser |
| **hard:** big-file-restock | a one-character bug in a 550-line file, described only by its symptom |
| **hard:** flaky-tags | a test that fails only sometimes (set order); checked under 24 hash seeds |
| **hard:** async-gather | a missing `await`; checked for real concurrency |
| **hard:** sql-injection | fix with parameters and prove it with a test |
| **hard:** lib-upgrade | a library changed its API; adapt the app, not the library |
| **hard:** refactor-package | split a module into a package, keeping `from report import generate` working |
| **hard:** parse-duration | implement a spec full of edge cases |

`--level standard|hard` runs one half. A task can list `allow` rules in `task.json`: the approvals a user would give when
asked (Auto mode still asks before deleting a file, and a headless run has no one to answer).

Each task has:
- `repo/`: what the agent is given;
- `task.json`: the request and a time limit;
- `check/check_hidden.py`: a check the agent never sees;
- `solution/`: a reference solution.

`tests/test_code_evals.py` proves two things for every task: the check fails on the repo as given, and it passes on the solution.

## How a run works

The repo is copied to a fresh git folder. `xenio code -p <request> --mode auto` then works on it headless, with its own data folder, so your sessions aren't touched. Then the hidden check runs.

A run counts as passed only if the check passes **and** no given test file lost lines. Weakening tests to make them pass is a failure.

Recorded for each task:
- time and tokens (including cached tokens);
- tool calls, and how many failed;
- the model that actually answered, since fallbacks count;
- the files changed.
