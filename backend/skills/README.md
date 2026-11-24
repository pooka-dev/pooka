# Agent skills

`SkillsCapability` (pydantic-ai-skills) loads every `*/SKILL.md` in this folder; the
agent pulls one in with `load_capability` when a task matches its description.

## Vendored from OfficeCLI

The `officecli*` skills are copied unmodified from
[iOfficeAI/OfficeCLI](https://github.com/iOfficeAI/OfficeCLI) `skills/` at commit
`fecece3ee` (release v1.0.163), licensed under the Apache License 2.0 — see
`OFFICECLI-LICENSE` and `OFFICECLI-NOTICE`.

They are written for a shell (`officecli add deck.pptx / --type slide`). In this app
the agent runs the same arguments through its `office` tool; the agent instructions
(`app/agents/prompts_office.py`) explain the mapping and which steps (install,
screenshots, resident mode) do not apply. The `morph-ppt` skills are not vendored:
they depend on helper shell scripts.

To update: copy the `SKILL.md` files again from the OfficeCLI release that
`scripts/install-officecli.sh` pins, and bump the commit above.

Add your own skills as `<name>/SKILL.md` with `name` and `description` front matter.
