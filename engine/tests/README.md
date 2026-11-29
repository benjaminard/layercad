# engine/tests/

| File | Covers |
|---|---|
| `test_core.py` | examples build watertight; params and errors; every check flags a known-bad shape; clean examples pass; 3MF project structure (Bambu metadata, filament slots, no G-code); STL/STEP |
| `test_lib.py` | printed bolt and nut don't overlap; thread sizes; hinge gaps (free vs fused); fitted holes are bigger than their pegs |
| `test_support.py` | support verdict and strict mode; cantilever vs bridge; sideways holes; orientation maths, search, and stable-bed rule; teardrops; code patching; make_support_free end to end |
| `test_install.py` | first run creates the models folder; bundled UI and starters up to date; config validation; `setup claude` edits only its own entry |
| `test_server.py` | token required; build/render over the API; writes confined to the workspace |

Rules: every check gets a shape it must flag and one it must not; every library feature
gets a test that the parts actually fit; tests must not need a slicer or network.
Run: `uv run pytest -q` (≈10 s).
