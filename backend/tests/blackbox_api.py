"""Black-box API tests for KazaLab (23 cases, no network, no real API key needed).

Run from the backend folder:

    pip install httpx            # needed by FastAPI's TestClient
    python tests/blackbox_api.py

The script drives the FastAPI app through its public HTTP interface only (status codes,
headers, response bodies). OCR and Gemini are never called: the analyze endpoint is
patched to a stub, and a dummy API key is used. Exit code is 0 only if all cases pass.
The file name does not start with ``test_`` on purpose, so ``unittest discover`` does not
pick it up and the unit-test count stays unchanged.
"""
import os, sys, time, io, base64, json, copy, shutil, tempfile
os.environ.update(GEMINI_API_KEY="dummy-not-a-real-key", ERISIM_PAROLASI="deneme-parola", ERISIM_KULLANICI="kazalab",
                  API_TABANI="", GUNLUK_ANALIZ_LIMITI="2", IS_SAKLAMA_SAATI="24", OCR_GEC_YUKLE="1")
STATIC = tempfile.mkdtemp()                       # stand-in for the built front end (frontend/dist)
open(os.path.join(STATIC, "index.html"), "w").write("<!doctype html><title>KazaLab test</title>")
os.environ["ON_YUZ_KLASORU"] = STATIC
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi.testclient import TestClient
import main
from test_sahne3b import ORNEK
from PIL import Image
JOBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jobs")
onceki = set(os.listdir(JOBS)) if os.path.isdir(JOBS) else set()
AUTH = {"Authorization": "Basic " + base64.b64encode(b"kazalab:deneme-parola").decode()}
res=[]
def t(i, name, got, exp):
    ok = got == exp; res.append((i,name,exp,got,ok)); print(("PASS" if ok else "FAIL"), i, name, "expected",exp,"got",got)
png=io.BytesIO(); Image.new("RGB",(300,200),"white").save(png,"PNG"); png=png.getvalue()
with TestClient(main.app) as c:
    t("BB01","health check without credentials",c.get("/healthz").status_code,200)
    t("BB02","no credentials",c.get("/api/status/abcdef12").status_code,401)
    t("BB03","wrong password",c.get("/",headers={"Authorization":"Basic "+base64.b64encode(b"kazalab:x").decode()}).status_code,401)
    t("BB04","correct credentials, front-end folder served",c.get("/",headers=AUTH).status_code,200)
    t("BB05","upload with non-image content type",c.post("/api/inspect",files={"file":("a.txt",b"hello","text/plain")},headers=AUTH).status_code,415)
    t("BB06","image content type but corrupt bytes",c.post("/api/inspect",files={"file":("a.png",b"not an image","image/png")},headers=AUTH).status_code,415)
    t("BB07","image larger than 15 MB (boundary)",c.post("/api/inspect",files={"file":("a.png",b"0"*(15*1024*1024+1),"image/png")},headers=AUTH).status_code,413)
    t("BB08","valid image accepted by inspect",c.post("/api/inspect",files={"file":("a.png",png,"image/png")},headers=AUTH).status_code,200)
    t("BB09","analyze without privacy confirmation",c.post("/api/analyze",files={"file":("a.png",png,"image/png")},data={"redactions":"[]","privacy_confirmed":"false"},headers=AUTH).status_code,400)
    t("BB10","analyze with malformed redaction list",c.post("/api/analyze",files={"file":("a.png",png,"image/png")},data={"redactions":"{bad","privacy_confirmed":"true"},headers=AUTH).status_code,422)
    pii=copy.deepcopy(ORNEK); pii["olay_ozeti"]="Surucu 12345678901 numarali kimlik ile ifade verdi"
    t("BB11","manual scene containing an ID number",c.post("/api/analyze/manual",json=pii,headers=AUTH).status_code,422)
    bad=copy.deepcopy(ORNEK); bad["araclar"][0]["yol"]="Olmayan Sk."
    t("BB12","manual scene referencing an unknown road",c.post("/api/analyze/manual",json=bad,headers=AUTH).status_code,422)
    t("BB13","status of an unknown job",c.get("/api/status/deadbeef",headers=AUTH).status_code,404)
    t("BB14","malformed job id",c.get("/api/status/..%2f..%2fetc",headers=AUTH).status_code,404)
    r=c.post("/api/analyze/manual",json=ORNEK,headers=AUTH); t("BB15","valid manual scene creates a job",r.status_code,200)
    d=r.json(); jid=d["job_id"]
    t("BB16","preview image is a PNG",c.get(d["onizleme_url"],headers=AUTH).headers["content-type"],"image/png")
    # state-based guards: put a fresh job into the "rendering" state, then call render/preview
    r2=c.post("/api/analyze/manual",json=ORNEK,headers=AUTH); jid2=r2.json()["job_id"]
    main.durumu_kaydet(os.path.join(JOBS,jid2),{**main._durumu_oku(os.path.join(JOBS,jid2)),"status":"rendering"})
    t("BB17","render request while the job is already rendering",c.post(f"/api/render/{jid2}",json={"sahne":r2.json()["sahne"]},headers=AUTH).status_code,409)
    t("BB18","scene edit while the job is rendering",c.post(f"/api/preview/{jid2}",json={"sahne":r2.json()["sahne"]},headers=AUTH).status_code,409)
    t0=time.time(); r1=c.post(f"/api/render/{jid}",json={"sahne":d["sahne"]},headers=AUTH); dur=time.time()-t0
    t("BB19","render of a valid scene (2D + 3D video)",r1.status_code,200)
    s=c.get(f"/api/status/{jid}",headers=AUTH).json()
    t("BB20","render completes",s["status"],"completed"); print("render seconds",round(dur))
    v2=c.get(s["video_url"],headers=AUTH); v3=c.get(s["video_3b_url"],headers=AUTH)
    t("BB21","top-down and 3D videos delivered as video/mp4",(v2.headers["content-type"],v3.headers["content-type"]),("video/mp4","video/mp4"))
    t("BB22","consistency report present",s.get("rapor") is not None,True)
    main.tutanagi_sahneye_cevir=lambda *a,**k:(None,None)
    k=[c.post("/api/analyze",files={"file":("a.png",png,"image/png")},data={"redactions":"[]","privacy_confirmed":"true"},headers=AUTH).status_code for _ in range(3)]
    t("BB23","daily analysis limit (limit=2): third request",k[2],429)
print("TOTAL",sum(1 for r in res if r[4]),"/",len(res))

shutil.rmtree(STATIC, ignore_errors=True)
for ad in set(os.listdir(JOBS)) - onceki:          # remove the job folders created by this run
    shutil.rmtree(os.path.join(JOBS, ad), ignore_errors=True)
sys.exit(0 if all(r[4] for r in res) else 1)
