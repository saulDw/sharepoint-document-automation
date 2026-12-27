"""Check the framing of footage videos: every shot at its start and near its end, with the real crop.

The red box is where the caption goes. Much faster than a storyboard (no voice needed).
Usage: python3 shot_sheet.py OUT_DIR story_key [story_key ...]  ->  OUT_DIR/shots_<key>.png
"""
import sys,json,subprocess,numpy as np
from concurrent.futures import ThreadPoolExecutor
import story
from PIL import Image,ImageDraw,ImageFont
F=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",15)
D=json.load(open("stories.json")); C=json.load(open("clips.json"))
def grab(c,t):
    r=subprocess.run(["ffmpeg","-loglevel","error","-ss",str(t),"-i",f"assets/clips/{c}.mp4","-frames:v","1","-threads","1","-f","image2pipe","-c:v","bmp","-"],capture_output=True).stdout
    import io; return np.array(Image.open(io.BytesIO(r)).convert("RGB")).astype(np.float32)
def tile(a):
    key,i,q,duo,t,p,H=a
    if "clip" in q: im=grab(q["clip"],q["at"]+t)
    else: im=story.photo_pixels(key,q["photo"]).astype(np.float32)
    cam=q.get("cam",[[.5,.5,1],[.5,.5,1]])
    o=Image.fromarray(np.clip(story.framed(im,cam,p,H),0,255).astype(np.uint8))
    w=150 if not duo else 213; o=o.resize((w,round(w*o.height/o.width)))
    d=ImageDraw.Draw(o); d.text((3,3),f"{i} {q.get('clip',q.get('photo'))}@{q.get('at','')}+{t}",font=F.font_variant(size=10),fill="yellow",stroke_width=2,stroke_fill="black")
    if not duo: d.rectangle((15,205,135,222),outline="red")
    return o
for key in sys.argv[2:]:
    jobs=[]
    for i,s in enumerate(D[key]["scenes"],1):
        for q in s.get("shots",[]): jobs+= [(key,i,q,False,.2,0,1920),(key,i,q,False,2.8,.9,1920)]
        for n,q in enumerate(s.get("duo",[])): jobs+=[(key,i,q,True,.2,0,900 if n==0 else 860),(key,i,q,True,5.5,.9,900 if n==0 else 860)]
    with ThreadPoolExecutor(4) as ex: T=list(ex.map(tile,jobs))
    W=1960;x=y=0;h=0;sheet=Image.new("RGB",(W,1500))
    for a,b in zip(jobs,T):
        if x+b.width>W: x=0;y+=h+4;h=0
        sheet.paste(b,(x,y)); x+=b.width+(2 if a[4]<1 else 8); h=max(h,b.height)
    sheet.crop((0,0,W,y+h)).save(f"{sys.argv[1]}/shots_{key}.png"); print(key,flush=True)
