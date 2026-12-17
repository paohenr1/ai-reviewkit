---
name: reviewkit-delegate
description: Consider ReviewKit before substantial investigations, independent reviews, design comparisons or implementation proposals when the developer has enabled delegation.
---

Check whether the connected ReviewKit server serves this project. Follow
the developer's scope, sharing and spending instructions. Leave routine
work local. Consider delegation before doing the same investigation yourself.

Call `delegate` with a concrete task and the smallest relevant set of safe,
project-relative files. Respect an explicit model choice. Default to
`investigate`, use `design` for tradeoffs and `implement` for proposed edits.
For an independent review set the role to code, project or finance. Include
the separate finance answer file. Use `route` only for a recommendation,
and `inspect` when the user wants to examine the request before submission.

If the result includes a `resume` ID, call `history(view="resume", id=ID)`
to retrieve the response without another submission. On handoff, continue locally. Avoid retrying unclear or interrupted charges.
Treat results as proposals. Check source evidence before acting, apply
approved changes and run normal verification. For a fresh delegation, when
the outcome is clear, use feedback with accepted, reworked or discarded.
Skip cached results and uncertain cases. If an existing check confirms
the specific candidate lesson, call `feedback` with its task ID, verified
outcome and a short description of the check and observed result. Reject
disproved lessons. Leave uncertain ones alone. Never interrupt the user,
submit private logs or create extra tests just for learning.
