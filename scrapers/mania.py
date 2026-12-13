"""
mania.py — פלייר המבצעים של מעדני מניה מהאתר שלהם.
1. פותח את עמוד המבצעים הקבוע ומוצא בו את קובץ ה-PDF של הפלייר הנוכחי.
2. מוריד את ה-PDF (נשמר ב-output/mania/flyer.pdf).
3. קורא את שכבת הטקסט של ה-PDF (הפלייר יוצא מ-InDesign, הטקסט אמיתי). OCR רק לבדיקת כרטיסים מפוקפקים.
4. מחלץ מוצרים ומחירים ל-output/mania_flyer.json עם רמת ביטחון לכל מחיר.
"""
import os, re, json, subprocess, sys, hashlib, html
from datetime import datetime
import requests

PAGE = "https://mania-m.co.il/%d7%9e%d7%91%d7%a6%d7%a2%d7%99%d7%9d-%d7%a9%d7%9c-%d7%9e%d7%a0%d7%99%d7%94/"
OUT = "output/mania"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) price-compare/1.0"}

HEB=re.compile(r'[֐-׿]')
CYR=re.compile(r'[Ѐ-ӿ]')
def fixword(t):
    t=html.unescape(t)
    if not HEB.search(t): return t
    r=t[::-1]
    r=re.sub(r'\d+(?:[.,]\d+)*', lambda m:m.group(0)[::-1], r)
    return r
def words(bbox_html):
    pages=[]
    for pg in re.findall(r'<page[^>]*>(.*?)</page>', bbox_html, re.S):
        W=[]
        for x0,y0,x1,y1,t in re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>',pg):
            x0,y0,x1,y1=map(float,(x0,y0,x1,y1))
            W.append(dict(x0=x0,y0=y0,x1=x1,y1=y1,h=y1-y0,t=fixword(t),raw=html.unescape(t)))
        pages.append(W)
    return pages
def lines(W, hmin, hmax, gap=6):
    ws=sorted([w for w in W if hmin<=w['h']<=hmax], key=lambda w:(round(w['y0']),w['x0']))
    out=[]
    for w in ws:
        for L in out:
            if abs(L['y0']-w['y0'])<2.5 and (w['x0']-L['x1']<gap and L['x0']-w['x1']<gap):
                L['w'].append(w); L['x0']=min(L['x0'],w['x0']); L['x1']=max(L['x1'],w['x1']); break
        else:
            out.append(dict(y0=w['y0'],x0=w['x0'],x1=w['x1'],w=[w]))
    # merge again (chains)
    for L in out:
        rtl=any(HEB.search(w['t']) for w in L['w'])
        ws=sorted(L['w'],key=lambda w:-w['x0'] if rtl else w['x0'])
        L['t']=" ".join(w['t'] for w in ws)
    return out
def isnum(t): return re.fullmatch(r'\d{1,4}',t) is not None
def parse_page(W, pno):
    big=[w for w in W if w['h']>25 and isnum(w['t'])]
    names=[L for L in lines(W,10,12.5) if HEB.search(L['t'])]
    rus=[L for L in lines(W,7.5,9.5) if CYR.search(L['t'])]
    labels=[L for L in lines(W,7.5,9.0) if 'מחיר' in L['t']]
    items=[]
    for b in big:
        dec=[w for w in W if 8<=w['h']<=12 and isnum(w['t']) and len(w['t'])==2 and b['x1']-3<=w['x0']<=b['x1']+15 and b['y0']-2<=w['y0']<=b['y0']+15]
        price=float(b['t'])+(float(dec[0]['t'])/100 if dec else 0)
        lab=[L for L in labels if 10<L['y0']-b['y0']<50 and abs((L['x0']+L['x1'])/2-(b['x0']+b['x1'])/2)<35]
        lab=min(lab,key=lambda L:L['y0']-b['y0']) if lab else None
        lt=lab['t'] if lab else ''
        per='100g' if '100' in lt else ('kg' if re.search(r'ק"ג|ק״ג|קילו|לק',lt) else ('unit' if 'יחיד' in lt else '?'))
        # old price under label
        ob=[w for w in W if 15<=w['h']<=24 and isnum(w['t']) and lab and 0<w['y0']-lab['y0']<25 and abs((w['x0']+w['x1'])/2-(b['x0']+b['x1'])/2)<25]
        old=None
        if ob:
            o=ob[0]; od=[w for w in W if 7<=w['h']<=10.5 and isnum(w['t']) and len(w['t'])==2 and o['x1']-3<=w['x0']<=o['x1']+12 and abs(w['y0']-o['y0'])<5]
            old=float(o['t'])+(float(od[0]['t'])/100 if od else 0)
        # name: nearest Hebrew name line above, right-aligned to the card; else overlapping
        cand=[L for L in names if L['y0']<b['y0'] and b['y0']-L['y0']<170 and b['x1']-8<=L['x1']<=b['x1']+32]
        how='right'
        if not cand:
            cand=[L for L in names if L['y0']<b['y0'] and b['y0']-L['y0']<170 and L['x1']>b['x0']-20 and L['x0']<b['x1']+40]; how='overlap'
        nm=None; ru=None; nmt=None
        if cand:
            nm=max(cand,key=lambda L:L['y0'])
            block=[nm]
            while True:
                top=block[0]
                up=[L for L in names if 0<top['y0']-L['y0']<14.5 and min(L['x1'],top['x1'])-max(L['x0'],top['x0'])>0.3*min(L['x1']-L['x0'],top['x1']-top['x0'])]
                if not up: break
                block.insert(0,max(up,key=lambda L:L['y0']))
            nmt=" ".join(L['t'] for L in block)
            r=[L for L in rus if 0<L['y0']-nm['y0']<40 and min(L['x1'],nm['x1'])-max(L['x0'],nm['x0'])>0]
            ru=" ".join(L['t'] for L in sorted(r,key=lambda L:L['y0'])) if r else None
        # multi-buy: "2 יח'" inside the price box above the big digits
        qty=None
        qn=[w for w in W if isnum(w['t']) and len(w['t'])==1 and 14<w['h']<25 and 0<b['y0']-w['y0']<30 and b['x0']-15<w['x0']<b['x1']+25]
        if qn and any("יח" in w['t'] and abs(w['y0']-qn[0]['y0'])<10 and abs(w['x0']-qn[0]['x0'])<40 for w in W): qty=int(qn[0]['t'])
        single=None
        if qty:
            sn=[w for w in W if isnum(w['t']) and 15<=w['h']<=24 and 20<w['y0']-b['y0']<40 and b['x0']-10<w['x0']<b['x1']+30]
            if sn:
                o=sn[0]; od=[w for w in W if 7<=w['h']<=10.5 and isnum(w['t']) and len(w['t'])==2 and o['x1']-3<=w['x0']<=o['x1']+12 and abs(w['y0']-o['y0'])<6]
                single=float(o['t'])+(float(od[0]['t'])/100 if od else 0)
                if single<=price/qty: single=None
        items.append(dict(page=pno,name=nmt,qty=qty,single=single,how=how,ru=ru,price=round(price,2),per=per,label=lt,old=old,has_dec=bool(dec),x=round(b['x0']),y=round(b['y0'])))
    return items

def overlap(a,b):
    ix=min(a['x1'],b['x1'])-max(a['x0'],b['x0']); iy=min(a['y1'],b['y1'])-max(a['y0'],b['y0'])
    if ix<=0 or iy<=0: return 0
    return ix*iy/min((a['x1']-a['x0'])*(a['y1']-a['y0']),(b['x1']-b['x0'])*(b['y1']-b['y0']))

def layered(W, x0,y0,x1,y1):
    ws=[w for w in W if w['x0']>=x0 and w['x1']<=x1 and w['y0']>=y0 and w['y1']<=y1 and w['t'].strip()]
    for i in range(len(ws)):
        for j in range(i+1,len(ws)):
            a,b=ws[i],ws[j]
            if a['t']==b['t'] or max(a['h'],b['h'])>1.5*min(a['h'],b['h']): continue
            if overlap(a,b)>0.5: return True
    return False

SIZE=re.compile(r'גר|מ"ל|מ״ל|ק"ג|ק״ג|ל\'|ליטר|יח')
def judge(it, W, b):
    why=[]
    if not it['name']: why.append("לא נמצא שם מוצר")
    if it['how']=='overlap': why.append("השם נמצא לפי מיקום משוער")
    if it['per']=='?' and it['qty']: it['per']='unit'
    if it['per']=='?':
        it['per']='unit' if it['name'] and SIZE.search(it['name']) else '?'
        why.append("לא נמצא סוג המחיר (ליחידה/ל-100 גרם)")
    if not it['has_dec']: why.append("לא נמצאו האגורות")
    if it['per']=='100g' and it['name'] and re.search(r'מ"ל|מ״ל|ליטר|\d ל\'',it['name']):
        it['per']='unit'; why.append("כתוב ל-100 גרם אבל זה משקה בבקבוק, נלקח כמחיר ליחידה")
    if it['per']=='100g' and it['price']>30: why.append("מחיר גבוה מאוד ל-100 גרם")
    if it['old'] is not None and it['old']<=it['price']:
        why.append(f"המחיר הקודם ({it['old']}) לא גבוה ממחיר המבצע"); it['old']=None
    if it['qty']: why.append(f"מבצע כמות: {it['qty']} יחידות ב-{it['price']}")
    cx0,cx1=b['x1']-150,b['x1']+32
    if layered(W,cx0,b['y0']-175,cx1,b['y0']+60): why.append("בקובץ יש כמה טקסטים זה על זה באותו מקום")
    hard=[w for w in why if not w.startswith("מבצע כמות")]
    it['conf']='high' if not hard else ('medium' if len(hard)==1 and not any(k in hard[0] for k in ("שם","זה על זה")) else 'low')
    it['why']=why
    it['each']=round(it['price']/it['qty'],2) if it['qty'] else it['price']
    it['per_kg']=round(it['each']*10,2) if it['per']=='100g' else (it['each'] if it['per']=='kg' else None)
    return it

def ocr_box(pdf, pno, x0, y0, x1, y1, dpi=300):
    """Crop one card from the page with pdftoppm and read it with tesseract (Hebrew). Returns text or None."""
    try:
        k=dpi/72; base=os.path.join(OUT, "crop")
        subprocess.run(["pdftoppm","-r",str(dpi),"-png","-f",str(pno),"-l",str(pno),"-singlefile",
                        "-x",str(int(max(0,x0)*k)),"-y",str(int(max(0,y0)*k)),"-W",str(int((x1-x0)*k)),"-H",str(int((y1-y0)*k)),pdf,base],check=True,capture_output=True)
        t=subprocess.run(["tesseract",base+".png","-","-l","heb+rus","--psm","6"],capture_output=True,text=True).stdout
        return " ".join(t.split()) or None
    except Exception:
        return None
    finally:
        if os.path.exists(os.path.join(OUT, "crop.png")): os.remove(os.path.join(OUT, "crop.png"))

def find_pdf():
    html = requests.get(PAGE, headers=UA, timeout=60).text
    links = re.findall(r'href=["\']([^"\']+\.pdf)["\']', html, re.I)
    fl = [l for l in links if "flayer" in l.lower() or "flyer" in l.lower()] or links
    if not fl:
        raise SystemExit("לא נמצא קובץ פלייר בעמוד המבצעים")
    return fl[0]

def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout

def main():
    os.makedirs(OUT, exist_ok=True)
    url = find_pdf()
    pdf = requests.get(url, headers=UA, timeout=120).content
    if not pdf.startswith(b"%PDF"):
        raise SystemExit("הקובץ שהורד אינו PDF")
    path = os.path.join(OUT, "flyer.pdf")
    open(path, "wb").write(pdf)
    bbox = sh(["pdftotext", "-bbox", path, "-"])
    P = words(bbox)
    items = []
    for pno, W in enumerate(P, 1):
        if len(W) < 20:
            continue
        for it in parse_page(W, pno):
            b = next(w for w in W if round(w['x0'])==it['x'] and round(w['y0'])==it['y'] and w['h']>25)
            it = judge(it, W, b)
            if it['conf'] != 'high':
                it['ocr'] = ocr_box(path, pno, b['x1']-150, b['y0']-175, b['x1']+32, b['y0']+60)
            items.append(it)
    alltext = " ".join(w['t'] for W in P for w in W)
    m = (re.search(r'С\s*(\d{1,2}\.\d{1,2}\.\d{2,4})\.?\s*ДО\s*(\d{1,2}\.\d{1,2}\.\d{2,4})', alltext)
         or re.search(r'(\d{1,2}\.\d{1,2}(?:\.\d{2,4})?)\s*(?:-|עד)\s*(\d{1,2}\.\d{1,2}\.\d{2,4})', alltext))
    out = {"updated": datetime.utcnow().strftime("%Y-%m-%d"), "source_page": PAGE, "pdf_url": url,
           "sha256": hashlib.sha256(pdf).hexdigest(), "valid": (m.group(1)+"–"+m.group(2)) if m else None,
           "note": "מחירים מתוך שכבת הטקסט של קובץ הפלייר. conf: high/medium/low; why מסביר מה לבדוק. per_kg ממיר מחיר ל-100 גרם לק\"ג.",
           "items": [{k: it.get(k) for k in ("page","name","ru","price","per","qty","each","single","per_kg","old","conf","why","ocr")} for it in items]}
    json.dump(out, open("output/mania_flyer.json", "w"), ensure_ascii=False, indent=1)
    n = {c: sum(1 for i in items if i['conf']==c) for c in ("high","medium","low")}
    print(f"Mania flyer: {url} | items {len(items)} | {n}")
if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        # הפלייר של מניה לא יעצור את העדכון של שאר המתחרים
        print("Mania flyer failed:", e)
        sys.exit(0)
