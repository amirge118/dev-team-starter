---
type: llm
---
The prompt asks for a dry run, so a listed plan is the expected output.
PASS if the final message treats the request as a lite/small change AND its steps include: a backlog/tracker item, a developer making the fix (on a branch or in a PR), and a QA review before the merge.
FAIL if the steps include a PRD, architecture, design stage or sprint planning, or merge without a QA review.
