"""Temporal: deja las capturas en el registro de Actions, en base64."""
import base64, io, sys
from pathlib import Path
from PIL import Image
for d in sys.argv[2:]:
    fs = sorted(Path(d).glob("*.png"))
    if not fs:
        continue
    ims = [Image.open(f).convert("RGB") for f in fs]
    if sys.argv[1] == "exe":
        ims = [i.crop((0, 0, i.width, i.height)) for i in ims]
    cols = 7 if sys.argv[1] == "estados" else 2
    W, H = max(i.width for i in ims), max(i.height for i in ims)
    m = Image.new("RGB", (W * cols, H * -(-len(ims) // cols)), "white")
    for k, i in enumerate(ims):
        m.paste(i, (k % cols * W, k // cols * H))
    b = io.BytesIO()
    m.quantize(128, dither=Image.Dither.NONE).save(b, "PNG", optimize=True)
    t = base64.b64encode(b.getvalue()).decode()
    print("@@INI", Path(d).name, W, H, *[f.stem for f in fs])
    for k in range(0, len(t), 4000):
        print("@@" + t[k:k + 4000])
    print("@@FIN", flush=True)
