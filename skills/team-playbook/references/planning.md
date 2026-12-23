# Planning: stand it up first, then widen

How the product-manager, the architect, `project-adopt` and the team-lead cut work into milestones and sprints. Goal: at the end of every milestone something **stands**, meaning it works, can be shown, and is understood. The next milestone widens it. Avoid milestones that are a mixed bag of layer work with nothing to show at the end.

## 1. Two kinds of milestone

| Kind | What it is | Use it for |
|---|---|---|
| **Slice** (vertical) | The thinnest path through every layer (UI → API → data → deploy) for one user flow. Everything not on that path is hard-coded, minimal or left out. | The first version of any user-visible capability; the first call to an outside service (one real call end to end before options, retries or caching). |
| **Widen** | Adds one axis to something that already stands: more cases, inputs or roles; a tool or option; error and empty states; polish. | Everything after the slice. One axis per milestone, so the result stays easy to explain. |
| **Foundation** (horizontal) | Work in one layer that no slice can run without. | Only the minimum the next slice needs: repo, CI, gate commands green, auth skeleton, schema conventions. At most one sprint. |
| **Hardening** (horizontal) | Cross-cutting work across what already exists. | Security holes, performance, accessibility, infrastructure moves, adoption baseline fixes, once at least one slice stands. |

**Deciding vertical or horizontal:** if the user would notice the result, make it a slice or a widen milestone. Horizontal milestones are allowed only as foundation or hardening, and each one names the slice it unblocks or protects ("unblocks M2 sign-in slice", "protects M1 upload flow"). If it can't name one, it waits in "Later".

Default order for a new project: **M0 foundation → M1 walking skeleton (slice of the core flow) → M2..n widen**, with other slices and hardening slotted in where they unblock or protect. For an adopted project the baseline fixes are hardening milestones, each grouped by what it protects, not one "Foundations" bucket.

## 2. Milestone card

Every milestone in `docs/ROADMAP.md` (and its tracker milestone or epic) uses this card. The prose is in `language.docs`.

```markdown
### M1 · <outcome name, not an activity: "Upload one file and see it in the list">
- **Kind:** slice | widen | foundation | hardening (unblocks/protects: <milestone>)
- **Stands when:** <one sentence: who can do what, where>
- **Demo:** 1. … 2. … 3. … (steps the user can follow on preview or locally)
- **Builds on:** <milestone> (what already stands)
- **In:** <capabilities in this milestone>
- **Out (on purpose):** <what is missing> → <milestone it lands in>
- **Exit criteria:** <testable checks: acceptance criteria met, demo passes, gates green>
- **Items:** <tracker keys>
```

## 3. Size and naming rules
- A milestone fits in 1–2 sprints and about 8 items. Bigger? Split it along the widen axis.
- A sprint serves one milestone. Don't mix items from several milestones to fill a sprint.
- Name the outcome ("Sign in with a magic link"), not the work ("Auth, CI and security fixes"). A name with "and" listing layers is a sign of a horizontal bucket: split it or justify it as foundation or hardening.
- Every story or task belongs to exactly one milestone; items with no milestone go to "Later".

## 4. Work item card

Every story, implementation task and bug has these fields before a developer or devops-engineer starts on it, in the tracker's own format (see the adapter). One line per field is enough for a small item.

```markdown
- **Goal:** <one sentence: who gets what, and why>
- **Acceptance:** <testable checks; Given / When / Then for user-visible behavior>
- **Failure case:** <at least one: a wrong, missing, repeated or denied input → what the user sees, and what stays unchanged>
- **Out of scope:** <what this item leaves out on purpose> → <the item or milestone it belongs to, or "not planned">
- **Verify by:** <the command, test or demo step that proves it>
```

- When a rule depends on a list or a threshold (which words, which statuses, how many days), write the list or the number in the item. "Large orders need approval" is not testable until the item says how large.
- Say what happens when nothing matches. A request that is silently ignored is a defect, so the item states the message or the record that shows it.
- An implementer who finds a missing field asks the owner (playbook rule 3) instead of guessing.
