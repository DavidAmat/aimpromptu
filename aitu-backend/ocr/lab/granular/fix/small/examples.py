"""3B.4.16 examples: one PNG per crop: the original crop on top, the scene-8 reading drawn in the middle, the final reading of fix/small drawn below (red critical, orange minor), drawn by headless chrome.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.small.examples <set>:<crop>:<tag> ...    -> /mnt/ssd2/aimpromptu/ocr/granular/fix/small/examples/<tag>.png
"""
import sys, subprocess, re
from pathlib import Path
from PIL import Image, ImageDraw
from aitu_ocr import drawing
from aitu_ocr.metrics import compare
from lab.granular.full import g4
drawing.CLEF_PLACE = True
OUT = Path('/mnt/ssd2/aimpromptu/ocr/granular/fix/small/examples')
def shot(svg, png):
    p = png.with_suffix('.svg'); p.write_text(svg)
    m = re.search(r'width="([\d.]+)"[^>]*height="([\d.]+)"', svg)
    W, H = int(float(m.group(1))), int(float(m.group(2)))
    html = png.with_suffix('.html'); html.write_text(f'<html><body style="margin:0;background:white;overflow:hidden"><img src="{p.name}" style="width:{W}px;height:{H}px"></body></html>')
    subprocess.run(['google-chrome', '--headless', '--disable-gpu', '--allow-file-access-from-files', f'--screenshot={png}', f'--window-size={W},{H + 400}', f'file://{html}'], capture_output=True, timeout=120)
    from PIL import ImageOps
    im = Image.open(png).convert('RGB'); bb = ImageOps.invert(im).getbbox()
    return im.crop((0, 0, im.width, min(im.height, bb[3] + 10))) if bb else im
for spec in sys.argv[1:]:
    st, cid, tag = spec.split(':')
    rows = [('original', Image.open(g4.DEFAULT_IMAGES / f'{cid}.png').convert('RGB'))]
    for name, rd in (('scene-8 (before)', Path(f'/mnt/ssd2/aimpromptu/ocr/granular/scene8/{st}/final/reader')), ('3B.4.16 (after)', Path(f'/mnt/ssd2/aimpromptu/ocr/granular/fix/small/trials/{st}/final/reader'))):
        truth = (g4.DEFAULT_TRUTHS / f'{cid}.ann').read_text(); read = (rd / f'{cid}.ann').read_text()
        c = compare(truth, read); w = []
        svg, _ = g4._spaced(cid, c, rd, read, g4.DEFAULT_IMAGES, True, w)
        crit = sum(1 for h in c.heads if h.severity == 'critical') + len(c.extra_heads_critical)
        rows.append((f'{name}: {crit} critical heads', shot(svg, OUT / f'_{tag}-{name[:5]}.png')))
    Wd = max(im.width for _, im in rows)
    ims = [(t, im.resize((Wd, int(im.height * Wd / im.width)))) for t, im in rows]
    H = sum(im.height + 40 for _, im in ims)
    out = Image.new('RGB', (Wd, H), 'white'); y = 0; d = ImageDraw.Draw(out)
    for t, im in ims:
        d.text((10, y + 10), t, fill=(0, 0, 160)); out.paste(im, (0, y + 40)); y += im.height + 40
    out.save(OUT / f'{tag}.png'); print(tag, [t for t, _ in rows])
