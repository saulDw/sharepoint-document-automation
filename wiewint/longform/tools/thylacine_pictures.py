"""Named pictures for the film from commons/: name -> (number, crop in fractions l t r b)."""
import json,re,html
from pathlib import Path
from PIL import Image
D=Path("assets/longform/thylacine"); C=D/"commons"
L=json.load(open(C/"list.json")); K=list(L)
N={"pair":(40,None),"zoo28":(43,(.005,.0,.945,.93)),"medland":(38,(.035,.04,.965,.845)),"jaws":(22,None),"family":(39,None),"cubs":(32,None),"pouch":(35,None),
 "otago":(16,None),"washington":(41,None),"fossils":(15,None),"bones":(17,None),"trap":(18,None),"bagged":(3,None),"hunter":(1,None),"held":(45,None),
 "skull":(14,None),"skull2":(13,None),"chicken":(23,None),"chicken_full":(24,(0,.06,1,1)),"batty":(47,None),"batty2":(46,None),"pelt":(34,None),"pup":(29,None),"fetus":(27,None),
 "emu":(4,(.02,.025,.98,.965)),"slide":(12,None),"tucker":(19,None),"alert":(2,None),"london":(48,(.04,.03,.96,.56))}
cr={"zoo36":30}
for n,(i,b) in N.items():
    f=next(C.glob(f"{i}.*")); im=Image.open(f).convert("RGB")
    if b: im=im.crop([int(b[0]*im.width),int(b[1]*im.height),int(b[2]*im.width),int(b[3]*im.height)])
    im.save(D/f"{n}.jpg",quality=95); cr[n]=i
def clean(a):
    a=re.sub(r'<span style="display: none;">.*?</span>',"",a or ""); return re.sub(r"\s+"," ",html.unescape(re.sub("<[^>]+>","",a))).strip() or "unknown"
out={n:{"title":K[i][5:].rsplit(".",1)[0],"artist":clean(L[K[i]]["artist"]),"lic":L[K[i]]["lic"]} for n,i in cr.items()}
for n,(k,u) in {"film35":("Last known footage of a Thylacine","unknown"),"fleay":("Thylacine footage compilation","Mr. Williamson (1911), David Fleay (1933)")}.items():
    out[n]={"title":k,"artist":u,"lic":"Public domain"}
json.dump(out,open(D/"credits.json","w"),indent=1,ensure_ascii=False)
for n,v in out.items(): print(n,v)
