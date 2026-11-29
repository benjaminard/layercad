# profiles/data/

Built-in printer and material profiles (TOML). One file per profile; the file's `id`
is what users and the AI pass (`printer="bambu_a1"`, `material="petg"`).
Fit and limit values are starting points; users calibrate with `examples/fit_test.py`
and override in `~/.printwright/profiles/`. Field reference: [../README.md](../README.md).
