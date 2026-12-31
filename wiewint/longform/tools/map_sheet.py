# run from wiewint/
import sys,time; sys.path.insert(0,"."); 
from longform import doc
import cv2,numpy as np
from multiprocessing import Pool
from PIL import Image
f=doc.Film("thylacine",speech=False); L=[]
for g in f.segs:
    for c,q in enumerate(g.scene["shots"]):
        if "map" in q:
            e=g.cuts[c+1] if c+1<len(g.cuts) else g.dur
            L+=[(g,g.cuts[c]+(e-g.cuts[c])*k) for k in ((.2,.95) if "time" in q or "keys" in q or isinstance(q.get("sea"),list) else (.6,))]
def one(i):
    g,t=L[i]; return cv2.resize(f.scene(g,t).astype(np.uint8),(480,270),interpolation=3)
with Pool(2) as p: ims=p.map(one,range(len(L)),chunksize=4)
while len(ims)%4: ims.append(ims[0]*0)
Image.fromarray(np.vstack([np.hstack(ims[r:r+4]) for r in range(0,len(ims),4)])).save(sys.argv[1])
