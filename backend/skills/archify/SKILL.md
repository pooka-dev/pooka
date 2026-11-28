---
name: archify
description: Draw checked, interactive diagrams (architecture, workflow, sequence, dataflow, lifecycle/state, ERD, class, tree, timeline, waterfall) with the diagram tools. Load when the user asks for a diagram, or when a system, process, schema, history or timing breakdown is easier to understand as a picture; also when a document or deck needs a diagram.
---

# Diagrams with Archify

Adapted for this server from [Archify](https://github.com/tt-a1i/archify) v3.3.0
(Apache-2.0; see `ARCHIFY-LICENSE` and `ARCHIFY-NOTICE` in the distribution). The upstream
skill drives a CLI and a browser; here you use three tools instead:

| Tool | Does |
|---|---|
| `diagram_reference(diagram_type)` | Schema, rules and an example for one type. Read it before every new spec. |
| `diagram(diagram_type, spec, name, title?)` | Renders an interactive `<name>.html` and, when available, `<name>.svg`. The built-in chat tool can also accept `summary` and display a diagram card. The local MCP tool returns file names. |
| `diagram_source(name)` | The spec an earlier diagram was rendered from, for revisions. |

Not available here: browser checks (`finalize`), screenshots, video/story export, code analysis,
explainer pages, PR diagrams, source links into a repository and remote brand images.

## 1. Choose the type

| Type | Use for |
|---|---|
| `architecture` | Components, services, trust boundaries, infrastructure; what a system is made of |
| `workflow` | Processes, approval gates, tool calls, runbooks, CI/CD; step-by-step plans |
| `sequence` | API call chains, request lifecycles, async traces, returns; back-and-forth between parties |
| `dataflow` | Pipelines, ETL/ELT, lineage, governance; where data, money or documents go |
| `lifecycle` | Status transitions, retries, waiting and terminal states; where an order or job stands |
| `erd` | Tables, columns, primary/foreign/unique keys, cardinality |
| `tree` | Single-parent containment: module trees, feature breakdowns, org charts |
| `class` | Classes, interfaces, selected members, inheritance/composition/dependency |
| `timeline` | When things happened: incident reviews, release histories |
| `waterfall` | Where the time went: span durations and nesting of one request or agent run |

Mermaid input: read it for topology and meaning, then write a fresh spec
(`flowchart` → workflow or architecture, `sequenceDiagram` → sequence, `stateDiagram` → lifecycle,
`erDiagram` → erd, `classDiagram` → class). Do not copy Mermaid styling.

## 2. Write the spec

1. Call `diagram_reference` for the type. Examples show field shape, not facts or defaults:
   use fresh ids and wording, and leave out the example's optional presentation fields
   (`subtitle`, `viewBox`, `visual_preset`, `via`, `labelAt`, `column_fit`) unless you need them.
2. Cover the question the user asked. Show the main path first and only the branches needed to
   answer it. There is no node, edge or card quota.
3. Keep every requested responsibility, direction, protocol and behaviour-changing condition.
   Put an approval, authorization or state gate on the node or arrow it affects; a card alone
   cannot qualify an unconditional arrow.
4. Relationship labels carry meaning (action, protocol, async). Keep them short; move detail into
   a node sublabel or a card. Omit a label only where the schema allows it and both ends already
   imply it.
5. Boundaries express real isolation, ownership, runtime or persistence facts and wrap only their
   members. Do not invent deployment facts.
6. Write in the conversation's language and set `meta.locale` (`en`, `ko`, `ja`, `zh-CN`, `es`,
   ...). Keep product, code, protocol and API names exact.
7. Ask for missing facts (dates, amounts, rules) instead of inventing them.

Per type (the reference repeats these):
- **Architecture**: `"layout": {"mode": "auto"}`, no positions or sizes; the renderer places
  components. Keep the canvas compact: put connected components next to each other.
- **Workflow**: `schema_version` 2; omit `viewBox`, node `width`, `yOffset` and route controls.
- **Sequence**: no self-messages; describe a participant's internal step in a note on a real
  message. Leave 44–66px below a note before the next message.
- **Dataflow**: 2–5 stages, rows 0–4, every flow labelled (≤ ~17 characters, CJK counts double).
  `security` variant = policy/PII, `dashed` = async batch, `emphasis` = primary data.
- **Lifecycle**: `schema_version` 3; list the happy path in `mainPath` and author every transition.
- **ERD**: every column with its SQL type and key roles; `fk` columns need `references`;
  one functional domain per rectangle of grid cells.
- **Class**: up to three grid columns; add rows instead of columns.
- **Tree**: `layout.direction: "right"` for directory/repository trees.

## 3. Render and repair

Call `diagram` with the complete spec and a short `name` (e.g. `checkout-flow`).

- On errors, change only what the messages name (they include the JSON path, allowed values and
  a suggested fix) and call `diagram` again with the same name. After three failed attempts,
  stop and tell the user what blocks the diagram.
- Warnings in a successful result are optional fixes; mention none of them unless they change
  the meaning.
- After success, tell the user what the diagram shows and where to open it. If the tool
  returned file names, point to those files in the configured workspace.

## 4. Revise

Rendering the same `name` replaces the diagram. In a later turn, call `diagram_source(name)` to
get the current spec, edit it, and render it again under the same name.

## 5. Diagrams in documents

The `.svg` is a static, light-theme image of the diagram. To put it in an Office document, insert
it with the office tool, for example
`office(["add", "deck.pptx", "/slide[2]", "--type", "picture", "--prop", "src=checkout-flow.svg"])`
(check `["help", "pptx", "picture"]` for sizing properties), then show the document with
`show_document`.
