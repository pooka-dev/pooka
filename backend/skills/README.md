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

## Adapted from Archify

`archify/SKILL.md` is adapted from [tt-a1i/archify](https://github.com/tt-a1i/archify)
v3.3.0 (`SKILL.md` + `references/authoring-defaults.md`), licensed under the Apache
License 2.0 — see `ARCHIFY-LICENSE` and `ARCHIFY-NOTICE`. It is rewritten for the
`diagram_reference` / `diagram` / `diagram_source` tools: CLI, browser, repository and
code-analysis steps are removed. Schemas and examples are not copied; the tools read them
from the pinned package (`scripts/install-archify.sh`), so they always match the renderer.

Skills for a switched-off or missing capability are hidden (`OFFICE_TOOLS_ENABLED`,
`ARCHIFY_ENABLED`), and bundled skill scripts are never executed (`scripts=False`).

Add your own skills as `<name>/SKILL.md` with `name` and `description` front matter.
