"""版本对齐：按页面主图哈希比对新旧两版 PDF，列出补入页/替换页与页码偏移；--apply 时把 ocr_dir 的识别结果迁移到新版页码
（倒序重命名，未匹配页的旧识别删除，以便重新识别），并刷新每页放置框。
用法: python align_pages.py <old_pdf> <new_pdf> <ocr_dir> [--apply]
"""
import sys, os, json, hashlib, glob
sys.stdout.reconfigure(encoding="utf-8")
import pymupdf

old_pdf, new_pdf, ocdir = sys.argv[1:4]
apply = "--apply" in sys.argv
def hashes(d):
    out = []
    for pg in d:
        im = sorted(pg.get_images(full=True), key=lambda x: x[2] * x[3], reverse=True)[0]
        out.append(hashlib.md5(d.xref_stream_raw(im[0])).hexdigest())
    return out
A = pymupdf.open(old_pdf); B = pymupdf.open(new_pdf)
ha, hb = hashes(A), hashes(B)
pos = {}
for i, k in enumerate(hb): pos.setdefault(k, i)
o2n, lost = {}, []
for i, k in enumerate(ha):
    j = pos.get(k)
    if j is None: lost.append(i + 1)
    else: o2n[i + 1] = j + 1
added = [i + 1 for i, k in enumerate(hb) if k not in set(ha)]
prev = None
for o, n in sorted(o2n.items()):
    if n - o != prev: print(f"旧 p{o} → 新 p{n}（偏移 {n-o:+d}）"); prev = n - o
print("新版独有页（补入/重拍）:", added)
print("旧版未匹配页（被替换）:", lost)
if not apply:
    sys.exit(0)
for f in sorted(glob.glob(os.path.join(ocdir, "p*.json")), reverse=True):
    old_p = int(os.path.basename(f)[1:5])
    if old_p not in o2n: os.remove(f); continue
    new_p = o2n[old_p]
    if new_p != old_p: os.rename(f, os.path.join(ocdir, f"p{new_p:04d}.json"))
for f in glob.glob(os.path.join(ocdir, "p*.json")):
    p = int(os.path.basename(f)[1:5]); d = json.load(open(f, encoding="utf-8"))
    page = B[p - 1]; bbox = None
    for b in page.get_text("dict")["blocks"]:
        if b["type"] == 1 and abs(b["width"] - d["iw"]) <= 2 and abs(b["height"] - d["ih"]) <= 2:
            bbox = list(b["bbox"]); break
    d.update(page=p, bbox=bbox or d.get("bbox"), rect=list(page.rect))
    json.dump(d, open(f, "w", encoding="utf-8"), ensure_ascii=False)
have = len(glob.glob(os.path.join(ocdir, "p*.json")))
print(f"已迁移识别结果 {have}/{B.page_count} 页，待识别 {B.page_count - have} 页")
