"""Draw the app icon: desktop/scripts/make-icon.py desktop/src-tauri/icons/icon-source.png,
then `npx tauri icon src-tauri/icons/icon-source.png` (in desktop/) makes every size."""
import sys
from PIL import Image, ImageDraw
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
m = 100  # macOS icon grid: art inside ~824 px
d.rounded_rectangle((m, m, S - m, S - m), radius=185, fill=(24, 28, 36, 255))
# stacked print layers, each a little narrower: a part being printed
cols = [(44, 111, 211), (66, 140, 236), (104, 172, 250), (160, 205, 255)]
h, gap, base = 92, 22, 800
for i, c in enumerate(cols):
    inset = 200 + i * 60
    y1 = base - i * (h + gap)
    d.rounded_rectangle((inset, y1 - h, S - inset, y1), radius=40, fill=c + (255,))
# nozzle above the top layer
cx = S // 2
d.polygon([(cx - 70, 250), (cx + 70, 250), (cx + 20, 318), (cx - 20, 318)], fill=(235, 238, 244, 255))
d.rectangle((cx - 100, 190, cx + 100, 250), fill=(235, 238, 244, 255))
img.save(sys.argv[1])
