---
name: queue-inspect
description: Check a queue job's status, attempts, blockers or saved output
---

A question about status, progress or whether a refinement happened is a read. For a known job, first use `queue show <id>`. Resolve an ID from the quoted job or list candidates if it is missing. Inspect the latest attempt, saved artifacts and dependency state. For a stuck worker, distinguish last recorded progress from current evidence.

## Completion

Return the job ID and actual result, partial output or blocker. Keep confirmation separate from status. A request to confirm what happened grants no permission to confirm refinement, ship, requeue, or start a second job.
