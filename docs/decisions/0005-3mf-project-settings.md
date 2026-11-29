# 0005 — Minimal project settings in 3MF

**Context.** Bambu Studio loads a 3MF without `project_settings.config` as geometry only,
losing parts and colours. Copying full presets breaks printer selection and warns about
G-code. Bambu's presets are AGPL data owned by Bambu.

**Decision.** Write preset *names* plus colours, and copy a whitelist of material values
per filament slot from the user's own Bambu/Orca install at export time. Never bundle them.

**Consequences.** Opens as a project with the right printer and colours; slots 2+ show a
project preset name (cosmetic). Without Bambu installed, only names are written.
Details: [../3mf-and-slicers.md](../3mf-and-slicers.md).
