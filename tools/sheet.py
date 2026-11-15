"""Contact sheets from a screenshot folder (mounted at /shots) for review: python tools/sheet.py <device> <theme> <outdir>  (4 pages per sheet, half size)."""
import glob, os, sys
from PIL import Image
dev, theme, out = sys.argv[1:4]
files = sorted(f for f in glob.glob(f"/shots/*-{dev}-{theme}.png") if not f.endswith("-full.png"))
os.makedirs(out, exist_ok=True)
for n in range(0, len(files), 4):
    ims = [Image.open(f) for f in files[n:n + 4]]
    w, h = 400, int(400 * ims[0].height / ims[0].width)
    sheet = Image.new("RGB", (w * len(ims) + 8 * (len(ims) - 1), h), (128, 128, 128))
    for i, im in enumerate(ims):
        sheet.paste(im.convert("RGB").resize((w, int(w * im.height / im.width))), (i * (w + 8), 0))
    sheet.save(f"{out}/{dev}-{theme}-{n // 4 + 1}.png")
    print(f"{dev}-{theme}-{n // 4 + 1}.png:", [os.path.basename(f).split('-' + dev)[0] for f in files[n:n + 4]])
