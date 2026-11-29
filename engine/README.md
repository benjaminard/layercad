# engine/

The LayerCAD Python package (`src/layercad`, documented in
[src/layercad/README.md](src/layercad/README.md)) and its tests.

```bash
uv sync                                   # Python 3.12 environment
uv run pytest -q                          # tests
uv run layercad build ../examples/bracket.py -p width=50
uv run layercad export ../examples/coaster.py out.3mf
uv run layercad serve ../examples      # API + app on http://127.0.0.1:8765
uv run layercad mcp                    # MCP server on stdio (for Claude)
```

Main dependencies: build123d (modeling, OpenCascade via OCP), bd_warehouse (threads),
manifold3d + trimesh + embreex (mesh checks), lib3mf, Pillow, Starlette/uvicorn,
websockets, mcp. See `pyproject.toml`.
