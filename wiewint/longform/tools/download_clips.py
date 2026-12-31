# run from wiewint/
# dl.py id id ... : download clips one by one
import json,sys,requests,time,pathlib
c=json.load(open("clips.json")); D=pathlib.Path("assets/clips")
for k in sys.argv[1:]:
    p=D/f"{k}.mp4"
    if p.exists() and p.stat().st_size>1000: continue
    for a in range(6):
        r=requests.get(c[k]["url"],headers={"User-Agent":"animal-video-montage/1.0"},timeout=120)
        if r.status_code==200: p.with_suffix(".part").write_bytes(r.content); p.with_suffix(".part").rename(p); break
        print(k,r.status_code,flush=True); time.sleep(20*(a+1))
    print("dl",k,flush=True); time.sleep(1.2)
print("ALLDONE",flush=True)
