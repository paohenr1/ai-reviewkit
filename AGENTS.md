# Working on InferTrim

## Before changing code

Read the current priorities in [PROJECT_PLAN.md](PROJECT_PLAN.md) and the
[contribution workflow](CONTRIBUTING.md#start-a-contribution).
Check the working tree, fetch the latest remote branches when available
and inspect open pull requests for overlapping work. Report an offline
baseline as unverified. Preserve local edits and use one branch per task.
Coordinate before editing another computer's active branch.

## While working

- Keep routing usable without memory. Pool verified guidance only. Keep evidence, proposals and checks private. Use the
  configured cloud project ID across devices. Local lesson numbers can differ.
- Verify a lesson against a current source or observed result. Earlier
  guidance can suggest a check. It cannot establish the result.
- Keep credentials, databases, vaults, private evaluations and machine
  configuration out of Git. Use synthetic inputs for tests.
- Respect the user's spending and sharing permissions. Never resubmit an
  uncertain paid request. Get authorization before external changes.

## Remove obsolete work with the change

Trace the consumers of replaced behavior. Remove obsolete implementations,
tests, fixtures, dependencies and instructions in the same change. Keep tests
that protect current contracts or meaningful regressions. Keep one-off studies
and their tests outside the checkout. Record conclusions and
limitations in RESEARCH.md and rely on Git history for completed experiments.
Every temporary component needs a concrete removal condition.

Follow the [cleanup rules](CONTRIBUTING.md#retiring-experiments). Run the
[lint checks](CONTRIBUTING.md#lint-and-review) and maintenance check before handoff. State what was removed and why any
temporary work remains. Never infer obsolescence from age alone or delete
private records, live data or another checkout's work as part of source cleanup.

## Before handing off

Run the relevant checks in [CONTRIBUTING.md](CONTRIBUTING.md). Update the
plan when priorities or decisions change. Put experiment details in
[RESEARCH.md](RESEARCH.md). Report the branch, commit, tests, unresolved
risks and next action. Distinguish local, pushed, merged and deployed work.
