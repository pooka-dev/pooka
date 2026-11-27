# Adding New Features

## Adding a New API Endpoint

Follow [How to: Add a New API Endpoint](howto/add-api-endpoint.md). It walks
through the schema, model, repository functions, service, dependency alias,
route and migration. See [Code Patterns](patterns.md) for the layer rules.

## Adding a Custom CLI Command

Commands are auto-discovered from `app/commands/`. See
[Commands Reference](commands.md#adding-custom-commands).

## Adding an AI Agent Tool (PydanticAI)

The PydanticAI agent in `app/agents/assistant.py` is the kept demo and
evaluation path. It serves `/ws/agent` only with `AI_MODEL=demo`. Ordinary chat
runs through the installed CLI. See
[ADR 0007](adr/0007-keep-template-surfaces.md).

```python
# app/agents/assistant.py
@agent.tool
async def my_tool(ctx: RunContext[Deps], param: str) -> dict[str, Any]:
    """Tool description for LLM - be specific about what it does."""
    # Access dependencies via ctx.deps
    result = await some_operation(param)
    return {"result": result}
```

See [How to: Add a New Agent Tool](howto/add-agent-tool.md).

## Adding a Database Migration

```bash
# From the repository root
make db-migrate    # Prompts for a message
make db-upgrade

# Or use the CLI from backend/
uv run pooka db migrate -m "Add notifications table"
uv run pooka db upgrade
```
