# Working on ReviewKit

## Before changing code

Read the current priorities in [PROJECT_PLAN.md](PROJECT_PLAN.md) and the
[two-computer workflow](CONTRIBUTING.md#working-from-two-computers).
Check the working tree, fetch the latest remote branches when available
and inspect open pull requests for overlapping work. Report an offline
baseline as unverified. Preserve local edits and use one branch per task.
Coordinate before editing another computer's active branch.

## While working

- Keep routing usable without memory. Preserve project isolation. Use the
  configured cloud project ID across devices. Local lesson numbers can differ.
- Verify a lesson against a current source or observed result. Earlier
  guidance can suggest a check. It cannot establish the result.
- Keep credentials, databases, vaults, private evaluations and machine
  configuration out of Git. Use synthetic inputs for tests.
- Respect the user's spending and sharing permissions. Never resubmit an
  uncertain paid request. Get authorization before external changes.

## Before handing off

Run the relevant checks in [CONTRIBUTING.md](CONTRIBUTING.md). Update the
plan when priorities or decisions change. Put experiment details in
[RESEARCH.md](RESEARCH.md). Report the branch, commit, tests, unresolved
risks and next action. Distinguish local, pushed, merged and deployed work.
