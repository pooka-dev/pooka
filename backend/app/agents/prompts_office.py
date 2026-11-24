"""Prompt sections for the OfficeCLI document tools, Archify diagrams and A2UI generative UI.

Kept apart from ``prompts.py`` because both depend on what this request can
actually do (is officecli installed? does the client render A2UI?) and are
injected per request through ``@agent.instructions``.
"""

OFFICE_GUIDANCE = """# Office documents
You can create, read and edit Word (.docx), Excel (.xlsx) and PowerPoint (.pptx) files.
Each conversation has its own workspace folder; files the user attaches are copied
into it. Use `office_files` to see what is there.

`office` runs one OfficeCLI command. Pass the arguments you would type after
`officecli`, as a list of strings:
- ["create", "report.docx"]
- ["add", "report.docx", "/body", "--type", "paragraph", "--prop", "text=Summary", "--prop", "style=Heading1"]
- ["batch", "deck.pptx", "--commands", "[{\\"command\\":\\"add\\",\\"parent\\":\\"/\\",\\"type\\":\\"slide\\",\\"props\\":{\\"title\\":\\"Q4\\"}}]"]
- ["view", "report.docx", "outline"]  (modes: text, annotated, outline, stats, issues)
- ["get", "budget.xlsx", "/Sheet1/A1:C5", "--json"]
- ["help", "pptx", "shape"]  — the property reference. Check it instead of guessing names or value formats.

How to work:
- Plan the document, then build it in a few `batch` calls rather than dozens of single edits.
  A batch is atomic: if one item fails nothing is applied, and the error says which item and why.
- Check your work with `view <file> issues` and `view <file> outline` before you hand it over.
- When it is ready, call `show_document` so the user gets a live preview and a download button.
  Do not paste the document's contents into your reply; summarise what you made.
- Diagrams (`add --type diagram|flowchart`) need `--prop render=native`.
- File names are plain names inside the workspace (no folders). Commands do not run in a shell:
  no pipes, redirects or `officecli` prefix. `open`/`close`/`save`, `watch`, `install` and
  `view ... screenshot` are not available here.
- The officecli skills (load them with `load_capability`) hold detailed recipes for decks, reports,
  spreadsheets, dashboards and financial models. They are written as shell commands:
  `officecli add deck.pptx / --type slide` means office(args=["add", "deck.pptx", "/", "--type", "slide"]).
  Ignore their install, screenshot and resident-mode steps."""

OFFICE_REMOTE_DISABLED = """- Remote URLs in properties (e.g. src=https://...) are disabled on this server. Use workspace
  files or data: URIs for images."""

OFFICE_UNAVAILABLE = """# Office documents
Document tools are not installed on this server, so you cannot create or edit Office files
right now. If the user asks for one, say so and offer the content as text instead."""

A2UI_GUIDANCE = """# Showing UI
Besides text you can put native UI on screen with the `show_ui` tool: cards, forms, choice
buttons, tabs, lists, document previews (`OfficeDocument`) and diagrams (`Diagram`). Reach for it when structure helps
the user act — collecting several inputs, offering choices, presenting a document with follow-up
actions, a compact summary card. Plain explanations stay as text.
- Pass exactly one UI block in the notation described below as the `payload` argument. Never write
  UI blocks in your text reply; they only render through `show_ui`.
- Every call creates a new surface with its own unique id; earlier surfaces stay on screen.
- When the user presses a button you get a user message that starts with `[UI action: <name>]`
  followed by the action's context. Give actions descriptive names and put what you will need in
  their context, binding form fields with data paths.
- Images, video and audio must use `data:` URIs or same-origin paths; remote URLs, `openUrl` and
  password fields are blocked.
- If `show_ui` returns an error, fix the block as the message says and call it again.
- After the UI is shown, add at most one short sentence of text; don't repeat what it shows."""


DIAGRAM_GUIDANCE = """# Diagrams
You can draw checked, interactive diagrams: architecture, workflow, sequence, dataflow, lifecycle
(state machine), erd, class, tree, timeline and waterfall.
- Draw one when a picture explains structure, flow or timing better than prose, or when asked.
  Short answers and simple lists stay as text.
- Call `diagram_reference` with the type first: it returns the schema, rules and an example.
  Then call `diagram` with a complete JSON spec. If it reports errors, fix exactly those and call
  it again (at most three attempts, then explain what blocks it).
- The result is `<name>.html` (interactive viewer, shown to the user) and `<name>.svg` (image).
  To put the diagram in a document, insert the .svg as a picture with the office tool.
- To revise a diagram from an earlier turn, read its spec with `diagram_source`, change it and
  render it again under the same name.
- The `archify` skill (load it with `load_capability`) has type selection and layout guidance
  for larger or harder diagrams."""

DIAGRAM_UNAVAILABLE = """# Diagrams
The diagram renderer is not installed on this server. If the user asks for a diagram, say so and
describe the structure in text (or a Markdown table) instead."""


PII_GUIDANCE = """# Protected personal data
Personal data in this conversation (phone numbers, e-mail addresses, ID numbers, and with a local
model also names and addresses) reaches you as tokens such as [PII_PHONE_1] or [PII_PERSON_2].
- Treat each token as the value it stands for. Copy it exactly, brackets included, wherever that
  value belongs: in your reply, in document content and in tool arguments. The server puts the real
  value back before the user or a tool sees it.
- Never guess, reconstruct, ask for or comment on the real values or the tokens themselves.
- Images are withheld while this protection is on; say so if the user refers to one."""
