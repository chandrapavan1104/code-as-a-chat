---
name: deploy-check
description: Check what actually reached production
---

Treat a status question as read-only. Resolve the project and call `project.deployment` with {} for the bound workspace or the explicitly named project. Compare the last verified server release with the latest attempt. Inspect the job receipt and compare the deployed commit and app version with the requested change where available. Check the relevant health or update endpoint.

## Completion

Give the version and evidence or say which check is unavailable. Never trigger deployment to answer a question.
