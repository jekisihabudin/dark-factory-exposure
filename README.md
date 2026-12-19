# Dark Factory — Three Agent Seats Build Exposure Hands-Off

A multi-agent "dark factory" built for the Dark Factory Hackathon
(Starfield Labs x BAND): three coding-agent seats — @planner, @builder,
@checker — in one BAND room plan, build, and check their own work with
no human steering during the run. The human sends one dispatch and
decides whether to accept what comes back.

## Result

- Task: Exposure, stage 1 complete (stages 2-4 not attempted).
- Dispatch: 19 Dec 2026, 09:44 WIB, one message pointing the band at
  `SPEC.md` (the full dispatch + stage-1 spec; BAND messages are capped
  at 5,000 characters). `SPEC.md` is included as setup evidence; the
  mandates stay generic with no task details.
- Seats: band-sdk[gemini] remote agents, model gemini-3.5-flash-lite.
  Successful model calls: planner 30, builder 158, checker 78.
- `room.json` is the full BAND room export; `usage.json` records model
  and cost honestly (token counts were not instrumented).
- `stage-1/` is the service the band built: Python 3.12 standard
  library only, SQLite persistence, its own `Dockerfile` and `RUN.md`.
  Endpoints include `/health`, `/releases`, `/advisories`
  (+ `/{id}/exploited`), `/deployments/` (+ `/{id}/scans`, `/{id}/changes`),
  `/exposures`, `/plans`, `/summary`, `/tokens`.
- The checker committed each passed work item; final commit `9136d1b` in the band's work repo
  (hashes are from that repo, not this packaging repo)
  "Complete Dark Factory Stage 1 implementation and tests".

## Run stage-1

Follow `stage-1/RUN.md`:

```bash
docker build -t exposure-stage1 stage-1/
docker run -d -p 8080:8080 -e PORT=8080 -v $(pwd)/stage-1/data:/app/data exposure-stage1
```

Without Docker: `cd stage-1 && PORT=8080 python3 server.py`, then
`curl localhost:8080/health`.

Tests: `cd stage-1 && PYTHONPATH=. python3 -m unittest discover -s tests`
(16 tests, OK at packaging time).

## Honest limits

- Verified by booting manually with Python 3.12, exercising HTTP
  (health, release create, restart persistence); Docker build was NOT
  verified (no Docker on our VM).
- Two earlier runs failed before this one: run 1 stalled on a
  tool-handler bug in our harness, run 2 on the previous model's
  20-requests/day free-tier quota. Both were caught, fixed outside the
  room, and restarted clean — no steering inside any run.
- Token usage unknown (not instrumented); Gemini free tier, cost
  expected $0 but unverified.
- `stage-1/run_tests.py` and `check_item*.py` have path bugs; use the
  unittest command above. `stage-1/RUN.md` docker commands assume the
  repo root as cwd.
- Room log scope: `room.json` (full export, 68 events) covers dispatch,
  decomposition, and the Item 1 verdict; later items are evidenced by
  staged checker commits, and no final report was posted in that room.
  See FACTORY.md "Run 3 room log — honest scope".
