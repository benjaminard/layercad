# Recipe: add an engine operation and expose it to the AI (and the app)

**Files:** `engine/src/printwright/engine.py`, `server/app.py` (`Hub.handle`),
`mcp/server.py`, `app/src/engine.ts` + UI if the app uses it, `docs/engine-api.md`,
`docs/mcp.md`, tests in `engine/tests/test_server.py`.

## 1. Engine operation (runs in the worker, can use the cache)

```python
def measure(self, ref: ModelRef, a: str, b: str) -> dict[str, Any]:
    """Distance between two selectors."""
    scene = self.scene(ref)
    ...
    return {"distance_mm": d, "summary": f"{d:.2f} mm"}
```

Return JSON-serialisable data. Include a `summary` string when an AI will read it.

## 2. API method

In `Hub.handle`: `if method == "measure": return await self.call_worker("measure", ref, a=params["a"], b=params["b"])`.
Methods that take a model reference automatically emit `focus` for MCP calls.

## 3. MCP tool

```python
@mcp.tool()
async def measure(path: str, a: str, b: str, params: dict | None = None) -> str:
    """Distance in mm between two faces/edges given as selector expressions."""
    e = await _engine()
    return (await e.call("measure", {**_model(path, params, None, None), "a": a, "b": b}))["summary"]
```

The docstring is what the AI sees: say what it does, the arguments, and when to use it.
Return text (or `[Image, text]`).

## 4. Document and test

Add the method to `docs/engine-api.md`, the tool to `docs/mcp.md`, and a test via the
Starlette TestClient (see `test_server.py`).
