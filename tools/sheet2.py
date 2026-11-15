import sys, os
from PIL import Image
out = sys.argv[1]; names = sys.argv[2:]
ims = [Image.open(f"/in/{n}.png").convert("RGB") for n in names]
w = 400; sheet = Image.new("RGB", (w * len(ims) + 8 * (len(ims) - 1), int(w * ims[0].height / ims[0].width)), (128, 128, 128))
for i, im in enumerate(ims): sheet.paste(im.resize((w, int(w * im.height / im.width))), (i * (w + 8), 0))
sheet.save(f"/out/{out}.png")
