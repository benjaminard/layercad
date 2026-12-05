# examples/

Example models. They double as test fixtures (`engine/tests/test_core.py` builds them
and expects clean print checks), so keep them printable.

| File | Shows |
|---|---|
| `bracket.py` | L-bracket: `face()` selection, `on()` placement, countersunk `hole()`, fillet on a selected edge |
| `coaster.py` | two-colour inlay: two Bodies on filaments 1 and 2, `extrude(..., dir=(0,0,1))` |
| `hinge.py` | print-in-place `pin_hinge` with countersunk screw holes |
| `jar.py` | coarse custom threads with `threaded_rod` and `tap`; jar and lid as separate objects (groups) |
| `nameplate.py` | two-colour text with `inlay()` |
| `fridge_magnet.py` | captive magnets: sealed pockets + automatic pause in the 3MF |
| `gridfinity_bin.py` | Gridfinity bin with a custom AA battery pocket (`size()`, `solid=True`) |
| `big_sign.py` | a sign longer than the bed, split into pieces with alignment pins |
| `gear_bearing.py` | `planetary()`: a gear bearing that prints assembled, three colours |
| `flexi_fish.py` | `articulate()`: any flat-bottomed shape becomes a flexi toy |
| `project_box.py` | `enclosure()` with standoffs, ports and vents for a Raspberry Pi |
| `load_hook.py` | `Load` and `fixed`: a hook that can be strength-checked |
| `scan_rig.py` | the scan rig: 111 pieces, one colour per plate, dovetails and press-fit inlays, `scan_rig_bodies()` |
| `fit_test.py` | calibration coupon: one hole per named fit plus a test peg |

Run one: `cd engine && uv run layercad build ../examples/jar.py`, or open the folder
in the app: `uv run layercad serve ../examples`.
New examples should have `params`, a docstring saying what they teach, and pass checks.
