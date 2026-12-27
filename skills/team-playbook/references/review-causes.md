# Causes of a rejected review

For qa-engineer and security-reviewer, when the result is `changes-requested`. The team health report counts these codes to find what keeps failing review, so choose what would have **prevented** the finding, not where it showed.

Count each finding that made you request changes once, under one code. Leave out findings that did not block. In a re-review, count only what blocks this round.

`causes: stale-docs 1, weak-test 2`

| Code | Use it when |
|---|---|
| `missed-requirement` | an acceptance criterion or the failure case is written in the item and the change does not meet it |
| `unclear-brief` | the item, design or ADR was missing, ambiguous or contradicted itself |
| `input-variant` | the same path, name or text in another form gets past a check: letter case, symlink, whitespace, encoding |
| `edge-state` | a failure, cancel, repeated click, concurrent run or cleanup path is wrong |
| `weak-test` | a test can't fail, its fixture or mock differs from the real thing, or the changed behavior has no test |
| `stale-docs` | documents, backlog or comments were not updated or contradict the code |
| `regression` | behavior that worked before broke |
| `not-synced` | a conflict, or the integration branch was not merged in |
| `access-gap` | a missing or wrong authorization, isolation, secret or exposure control that no code above explains |
| `design-gap` | the page differs from the design, or fails accessibility |
| `other` | none of these; name the cause in the finding |
