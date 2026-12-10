"""The glyphs the network learns from: the signs of the matchers' records whose ink touches nothing (one connected blob of the raw ink, of a sign's
size): their box is exact. Writes ``alteraciones-trial/net/glyphs/`` and ``glyphs.json``; ``data.BAD`` lists the ones seen broken by eye.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.signnet.harvest
"""
import json,glob,cv2,numpy as np,sys
from collections import Counter,defaultdict
from pathlib import Path
sys.path.insert(0,'ocr')
from lab.granular import tiles as t
R={'#':((14,34),(46,80)),'n':((10,26),(46,82)),'b':((12,30),(40,72)),'x':((16,34),(16,34)),'bb':((28,52),(40,72))}
out=[];n=Counter();G='/mnt/ssd2/aimpromptu/ocr/granular/'
Path(G+'alteraciones-trial/net/glyphs').mkdir(exist_ok=True)
for f in sorted(glob.glob(G+'match/units/*.json')):
    recs=[r for r in json.load(open(f)) if r['match']=='full']; cid=Path(f).stem
    S=[p for r in recs for p in r['parts'] if p['label']=='alteracion']
    if not S: continue
    try: cr=t.Crop(cid)
    except Exception as e: continue
    ink=cr.img<max(150,cr.thr)
    k,lab,st,_=cv2.connectedComponentsWithStats(ink.astype(np.uint8),connectivity=8)
    done=set()
    for p in S:
        s=p['sign']; sg=cr.o['signs'][p['ocr'][1]]; cx,cy=int(sg['x']),int(sg['y'])
        if (cx,cy) in done: continue
        done.add((cx,cy)); n[(s,'all')]+=1
        w=lab[max(0,cy-20):cy+21,max(0,cx-12):cx+13]; ids=[i for i in np.unique(w) if i]
        for i in ids:
            x,y,ww,hh,a=st[i]; (w0,w1),(h0,h1)=R[s]
            if w0<=ww<=w1 and h0<=hh<=h1 and a>120 and abs(x+ww/2-cx)<14 and abs(y+hh/2-cy)<22:
                g=cr.img[y-1:y+hh+1,x-1:x+ww+1].copy(); m=lab[y-1:y+hh+1,x-1:x+ww+1]==i
                if g.shape[0]<hh or g.shape[1]<ww: continue
                m=cv2.dilate(m.astype(np.uint8),np.ones((3,3)))>0
                g[~m]=255
                name=f"{n[(s,'all')]:05d}_{s.replace('#','s')}"
                cv2.imwrite(f"{G}alteraciones-trial/net/glyphs/{name}.png",g); n[(s,'clean')]+=1
                out.append(dict(file=name+'.png',kind=s,pdf=cid.split('__p0')[0],crop=cid,box=[int(x),int(y),int(x+ww),int(y+hh)],small=bool(sg.get('small'))))
                break
json.dump(out,open(G+'alteraciones-trial/net/glyphs.json','w'))
print(n); c=defaultdict(Counter)
for o in out:c[o['pdf']][o['kind']]+=1
print(len(c)); 
for k,v in c.items():print(k,dict(v))
