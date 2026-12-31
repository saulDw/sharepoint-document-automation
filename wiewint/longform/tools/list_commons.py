"""One polite request at a time; waits as long as Wikimedia asks."""
import sys,json,time,requests
sys.path.insert(0,"."); import photos
from pathlib import Path
out=Path("assets/longform/thylacine/commons"); out.mkdir(parents=True, exist_ok=True); H={"User-Agent":photos.UA}
def get(url,params=None,tries=25):
    for i in range(tries):
        r=requests.get(url,params=params,headers=H,timeout=60)
        if r.status_code==200: return r
        if r.status_code!=429 and r.status_code<500: raise SystemExit(f"{r.status_code} {url}")
        ra=r.headers.get("retry-after","")                      # as long as the server asks, and longer every time
        w=max(int(ra) if ra.isdigit() else 60,1)+min(5*i,60); print(time.strftime("%H:%M:%S"),r.status_code,"retry-after",ra,"wait",w,flush=True); time.sleep(w)
    raise SystemExit("gave up")
if not (out/"list.json").exists():
    a={}
    for q in ("thylacine","Thylacinus cynocephalus","Tasmanian tiger"):
        r=get("https://commons.wikimedia.org/w/api.php",{"action":"query","generator":"search","gsrsearch":q,"gsrnamespace":6,"gsrlimit":50,"prop":"imageinfo","iiprop":"url|size|mime|extmetadata","iiurlwidth":1920,"format":"json"}).json()
        for p in r.get("query",{}).get("pages",{}).values():
            ii=p["imageinfo"][0]; m=ii["extmetadata"]; g=lambda k:m.get(k,{}).get("value","")
            a[p["title"]]=dict(w=ii["width"],h=ii["height"],mime=ii["mime"],url=ii["url"],thumb=ii.get("thumburl"),lic=g("LicenseShortName"),artist=g("Artist"),date=g("DateTimeOriginal"),desc=g("ImageDescription")[:400],page=ii["descriptionurl"])
        time.sleep(5)
    (out/"list.json").write_text(json.dumps(a,indent=1)); print("LIST",len(a),flush=True)
