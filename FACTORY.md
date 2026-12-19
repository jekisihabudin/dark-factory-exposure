# FACTORY.md — Dark Factory

## What this factory is

A band of three coding-agent seats that takes one job, plans it, builds it,
checks its own work and hands over a finished service — with no human
steering during the run. The human only pastes the job in and decides
whether to accept what comes back.

## Seats

| Seat | Owns | Handoff |
|---|---|---|
| **@planner** | Turns a job into a small ordered list of work items, each with acceptance criteria. Never writes product code. | Posts work items to the room board and mentions @builder. |
| **@builder** | Implements one work item at a time in the workdir, in small verifiable steps. Never marks its own work done. | Mentions @checker with the changed files and how to run them. |
| **@checker** | Runs the checks (tests, boot check, lint). Pass = marks the item done. Fail = sends it back with the exact failing output. | Posts a verdict per item; at the end writes the handover note. |

Seats are designed to share one room, coordinating through room
messages and the work-item board. (In run 3 the seats also belonged
to earlier failed-run rooms; see honest scope below.) A seat only acts on
messages that mention it or on board items assigned to it.

## Rules every seat follows

1. Small steps: one work item, one change set, one check.
2. Never claim a result you did not run. Quote the command and its output.
3. If a check fails twice on the same item, stop and hand the item back to
   the planner with the failure log instead of guessing a third fix.
4. No secrets in the room, the repo or the video. Keys come from the
   environment only.
5. The finished service must build and run from a clean container with no
   outbound network access.

## How a run works

```
job pasted into room
  → @planner decomposes it into work items (board: queued)
  → @builder takes the first item, implements, mentions @checker
  → @checker runs the checks
      pass → item done, next item
      fail → item back to @builder with the failure log (max 2 retries)
  → all items done → @checker writes handover.md (what was built,
    how to run it, what was verified, what is still open)
```

## Technology

- **BAND Desktop** (required): the room the band works in. Seats connect
  through the open-source MIT `band-sdk` (`band-sdk[gemini]` adapter);
  each seat keeps its own runtime, prompt and model.
- **Models**: any model is allowed (open-weight is the event's focus, not
  a requirement); this factory defaults to the Gemini free tier through
  an API — Gemini is not open-weight — and the model is swappable via env,
  including to an open-weight model served through an API.
- **Local rehearsal**: a `factory/` harness in our working repo (not
  included in this submission repo) mirrors the same room /
  seat / mandate shape in stdlib-only Python, so the factory can be
  rehearsed and tested without a BAND account. Same mandates, same
  handoff protocol.
- **Service runtime**: Python 3.12 stdlib only, Docker `python:3.12-slim`,
  no network needed at runtime.

## What is generic vs what is job-specific

Generic (in this repo, reusable for any project): the three mandates, the
room protocol, the retry and handover rules, the checker gates.
Job-specific (only ever in the job pasted into the room): the task text,
its stages, its tests, its file and endpoint names.

## Reuse

Open-source libraries and models are ours to reuse. Nothing in the mandates is copied from another team's
factory.

## Run 3 room log — honest scope

`room.json` is the full export of the run-3 room (68 events). It shows:
the single human dispatch (09:44 WIB), the planner's decomposition
handoff to @builder, the builder's Work Item 1 handoff to @checker, and
the checker's Item 1 pass verdict with command and output (09:49 WIB),
plus tool-call/result events. Two-way @mention handoffs between all
three seats are present, but thin: one text message per seat.

Text messages in this room stop after Item 1. The seats also belonged
to the two earlier (failed) run rooms, and later handoffs appear to
have gone there instead. Items 2-5 and the final stage-1 commit
(9136d1b, 10:12 WIB) are evidenced by the checker's staged commits in
the result repository, not by text in this room. No checker final
report was posted in the run-3 room. We do not claim a complete room
log for every item.

Note: the protocol's final `handover.md`/final report was not produced
in run 3; stage completion is evidenced by staged commits (see above).
Commit hashes cited are from the band's work repo, not this repo.
