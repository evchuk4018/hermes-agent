"""Convert time-stamped CDP frames into a real-time 20fps motion review."""

from PIL import Image
from pathlib import Path
import sys

src = Path(sys.argv[1])
frames = sorted(src.glob("*.jpg"))
times = [float(f.stem) for f in frames]
t = times[0]
i = 0
motion = []
while t <= times[-1]:
    while i + 1 < len(times) and times[i + 1] <= t:
        i += 1
    with Image.open(frames[i]) as img:
        motion.append(
            img.resize((390, 844), Image.Resampling.LANCZOS).convert(
                "P", palette=Image.Palette.ADAPTIVE, colors=256, dither=Image.Dither.NONE
            )
        )
    t += 0.05
motion[0].save(
    sys.argv[2], save_all=True, append_images=motion[1:], duration=50, loop=0, optimize=False
)
gif = Image.open(sys.argv[2])
print(len(frames), round(times[-1] - times[0], 2), gif.size, gif.n_frames)


def sheet(names, path):
    img = Image.new("RGB", (len(names) * 260, 563), "#111")
    for n, name in enumerate(names):
        img.paste(
            Image.open(src / (name + ".png")).resize((260, 563), Image.Resampling.LANCZOS),
            (260 * n, 0),
        )
    img.save(path)


for n, names in enumerate(
    [
        ["launch", "activity", "task", "voice", "keyboard"],
        ["sent", "chat", "drawer", "search", "settings"],
    ]
):
    sheet(names, src / f"review{n}.png")
