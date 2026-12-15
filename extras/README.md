# Optional design skills

Not loaded by the plugin. These two skills are large (about 6k tokens each time they run) and trigger on any UI work, so install them only in projects that build UI, at project level:

```bash
mkdir -p .claude/skills
cp -R <plugin>/extras/ui-ux-pro-max .claude/skills/              # design intelligence, needs Python 3
cp -R <plugin>/extras/redesign-existing-projects .claude/skills/  # anti-generic audit and redesign method
```

Then set `modules.design_intelligence` / `modules.anti_generic_audit` to `true` in `.claude/dev-team.json`. `project-setup` offers to do both.

| Skill | Source | License |
|---|---|---|
| `ui-ux-pro-max` | nextlevelbuilder/ui-ux-pro-max-skill | MIT (see its LICENSE) |
| `redesign-existing-projects` | Leonxlnx/taste-skill | MIT (see its LICENSE) |
