# docs/

| Page | What's in it |
|---|---|
| [getting-started.md](getting-started.md) | Install, open the app, connect Claude, set your printer |
| [modeling-guide.md](modeling-guide.md) | Writing models: shapes, selection, placement, hardware, threads, joints, colours, printability |
| [engine-api.md](engine-api.md) | Every WebSocket API method and event, with params and results |
| [mcp.md](mcp.md) | Setting up Claude, the tools, and the loop an AI should follow |
| [3mf-and-slicers.md](3mf-and-slicers.md) | What Bambu Studio / Orca need in a 3MF, what breaks them, how we tested |
| [frameworks.md](frameworks.md) | Gridfinity, IKEA SKADIS, and the real-world sizes table |
| [scan-rig.md](scan-rig.md) | The printable scan rig: fitted bins from 2-3 phone photos |
| [decisions/](decisions/) | Architecture decision records: what we chose and why |
| [recipes/](recipes/) | Step-by-step guides to extend each part of the system |

The AI-facing modeling guide is `engine/src/layercad/docs/llms.txt` (served by the
`get_api_docs` MCP tool). `modeling-guide.md` is the human version; keep both in sync.
