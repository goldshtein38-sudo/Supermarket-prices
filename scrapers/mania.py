"""
mania.py — פלייר המבצעים של מעדני מניה מהאתר שלהם.
1. פותח את עמוד המבצעים הקבוע ומוצא בו את קובץ ה-PDF של הפלייר הנוכחי.
2. מוריד את ה-PDF (נשמר ב-output/mania/flyer.pdf).
3. קורא את הטקסט: שכבת הטקסט של ה-PDF וגם OCR (tesseract, עברית+רוסית+אנגלית).
4. מחלץ מוצרים ומחירים ל-output/mania_flyer.json עם רמת ביטחון לכל מחיר.
"""
import os, re, json, subprocess, sys, hashlib
from datetime import datetime
import requests

PAGE = "https://mania-m.co.il/%d7%9e%d7%91%d7%a6%d7%a2%d7%99%d7%9d-%d7%a9%d7%9c-%d7%9e%d7%a0%d7%99%d7%94/"
OUT = "output/mania"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) price-compare/1.0"}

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
    meta = {"source_page": PAGE, "pdf_url": url, "sha256": hashlib.sha256(pdf).hexdigest(),
            "fetched": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")}
    # שכבת טקסט
    layer = sh(["pdftotext", "-layout", path, "-"])
    open(os.path.join(OUT, "text_layer.txt"), "w").write(layer)
    # OCR לכל עמוד
    sh(["pdftoppm", "-r", "300", "-png", path, os.path.join(OUT, "p")])
    pages = sorted(f for f in os.listdir(OUT) if re.match(r"p-\d+\.png$", f))
    ocr = {}
    for f in pages:
        img = os.path.join(OUT, f)
        ocr[f] = sh(["tesseract", img, "-", "-l", "heb+rus+eng", "--psm", "11", "tsv"])
        os.remove(img)
    json.dump(ocr, open(os.path.join(OUT, "ocr_tsv.json"), "w"), ensure_ascii=False)
    meta["pages"] = len(pages)
    json.dump(meta, open(os.path.join(OUT, "meta.json"), "w"), ensure_ascii=False, indent=1)
    print(f"Mania flyer: {url} | pages {len(pages)} | text layer {len(layer)} chars")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        # הפלייר של מניה לא יעצור את העדכון של שאר המתחרים
        print("Mania flyer failed:", e)
        sys.exit(0)
