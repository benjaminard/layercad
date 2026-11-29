# 0002 — Scene as the universal contract

**Context.** Several model languages, checks, exporters, a viewer and AI tools must all
work together and grow independently.

**Decision.** Every backend returns a `Scene` of `Body`s (shape, name, colour, filament,
role, group). Everything else consumes only Scenes.

**Consequences.** A new backend gets checks, export, preview and MCP for free. Body
fields are a public contract: add fields with defaults; don't rename.
