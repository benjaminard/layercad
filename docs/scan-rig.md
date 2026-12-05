# The scan rig: fitted bins from 2-3 phone photos, nothing to measure

The scan rig is a small printed photo stage. It has a floor and two walls edged with
markers, plus three docks that hold your phone (in its case) for three photos: from
above, from the front and from the side. Drop the photos on LayerCAD. It works out each
object's exact outline and height, and makes a Gridfinity bin with a pocket that fits.

You don't measure anything, and the phone doesn't need to sit perfectly. The markers'
positions are known to a fraction of a millimetre, so every photo is checked against
them. LayerCAD works out your camera's lens and exactly where the phone was for each shot.

Accuracy on test photos: pockets come out 0.2-0.9 mm bigger than the object all round,
never smaller. Heights are within about 0.5 mm.

## What you print

Print the `scan_rig` example (`examples/scan_rig.py`): 111 pieces, all PLA, no
supports, no AMS. Every plate is a single colour, so swap the spool between plates:

- **White plates** (about 11 on a 256 mm bed, 26 on an A1 mini): floor tiles, walls,
  mast, arm, stands, docks and the phone clamp.
- **Black plates** (2 on a 256 mm bed, 4 on an A1 mini): the marker squares.

Every piece is under 170 mm, so it fits every Bambu printer, the A1 mini included.
Matte white PLA works best (no glare), with a true black. Print at 0.2 mm layers.

## Assembly

All pieces slide or press together; no glue or screws.

1. **Markers.** Each black marker piece presses into its numbered window from the back of
   its floor tile or wall piece, followed by its small white backing post.
   The piece names match (`marker_12_black` goes in `floor_…` at marker 12).
2. **Floor.** Slide the 16 tiles together on their dovetails into a 380 × 380 mm square.
3. **Walls.** The back wall and the left wall each slide together from 4 pieces, then down
   onto the floor's edge tongues.
4. **Top dock.** Slide the mast bracket down the rails on the outside of the back wall.
   Stack the two mast pieces on it, then the arm (it reaches over the middle).
   The top dock goes on under the arm's far end.
5. **Front stand.** Its base slides onto the floor's front edge. Then come the two post
   pieces and the tilted front dock.
6. **Side stand.** Its base slides onto the right edge. Then the post and the low side dock.
7. **Phone clamp.** Set the phone screen-down on the bar, against the fixed jaw. Slide
   the sliding jaw up to it and turn the thumbscrew until the phone is snug. Use the
   phone in its normal case. The clamp takes phones 60-100 mm wide and up to 22 mm thick.

## Taking the photos

1. Put the object on the plain middle of the floor, inside the marker border.
   Scan one object at a time.
2. Slide the clamp, phone and all, into each dock in turn, camera end first, and take a
   photo at **1x** (the same zoom for all three):
   - **top dock**, looking straight down;
   - **front dock**, looking down at about 40°;
   - **side dock**, level, at object height.
3. Even light, no harsh shadows. Overhead room light plus a window is fine; avoid direct
   sun across the floor.
4. Drop all the photos on LayerCAD's 3D view **together** (select them all, then drag),
   or ask Claude to use the `scan_photos` tool with the files. LayerCAD makes
   `<name>_bin.py` and shows a check image: a green outline and the height on every photo.

One photo from above works too (give the height). It is good for flat things. Tall
things come out a few mm too big on the side away from the camera, so use all three
photos for those.

## Things that don't scan well

- **White or very pale objects** on the white floor: they don't stand out. Scan a darker
  object of the same shape, or colour the object in with a marker.
- **Glass and shiny chrome**: they reflect the floor. Cover them with masking tape.
- **Hollows** such as the inside of a cup come out filled, which is what a pocket needs.

## How it works

See the module docs in `engine/src/layercad/lib/scan.py`. In short:

- The markers give each photo's exact camera position. All the photos are solved
  together for the lens's focal length and distortion.
- In every photo, the object is whatever isn't the white rig.
- A block of tiny cubes over the floor is carved down to the cubes that every photo sees
  as object (the visual hull).
- The top photo trims floor-level slivers.
- The level side photo gives the exact height.

The camera layout matters, and was found by testing:

- The front camera must look down so it sees the floor around the object.
- The side camera must be level with the object, or the height can't be measured.

The rig's marker layout lives in one place, `engine/src/layercad/lib/scanrig.py`.
The CAD and the scanner both read it, so they can't disagree.
