# scripts/

- `sync-package-assets.sh` — build the app and copy it plus `examples/*.py` into the Python package (`engine/src/layercad/ui`, `engine/src/layercad/starters`). Run it after changing `app/` or `examples/`; a test fails if they drift.
