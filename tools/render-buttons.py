"""Generate ac-buttons.h from the vector master. Build time only."""
from pathlib import Path
import subprocess

scale = 8
width, height = 67, 33 * 9
svg = Path(__file__).with_name("ac-buttons.svg")
png = subprocess.check_output(["rsvg-convert", "-z", str(scale), svg])
rgba = subprocess.check_output(
    ["ffmpeg", "-loglevel", "error", "-i", "-", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
    input=png,
)
if len(rgba) != width * height * scale**2 * 4:
    raise ValueError("Unexpected sprite sheet dimensions")

# Average coverage and premultiplied channels to keep the outlines clean.
print("static const uint32_t buttons[9 * 33][67] = {")
for y in range(height):
    row = []
    for x in range(width):
        sums = [0, 0, 0, 0]
        for j in range(scale):
            start = ((y * scale + j) * width + x) * scale * 4
            for i in range(start, start + scale * 4, 4):
                alpha = rgba[i + 3]
                for c in range(3):
                    sums[c] += rgba[i + c] * alpha
                sums[3] += alpha
        a = round(sums[3] / scale**2)
        rgb = [round(v / sums[3]) if a else 0 for v in sums[:3]]
        row.append("0x%02x%02x%02x%02xu" % (a, *rgb))
    print("    {" + ",".join(row) + "},")
print("};")
