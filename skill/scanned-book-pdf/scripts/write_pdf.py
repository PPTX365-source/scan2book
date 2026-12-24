"""写入成品：三级书签 + 目录页整行跳转 + 隐形 OCR 文字层 + 删除外链，另存新文件（不改原文件）。
用法: python write_pdf.py <pdf> <toc_json> <ocr_dir> <out_pdf> [--skip-text 含此文字的行不写入文字层]
"""
import sys, os, json, glob, time
sys.stdout.reconfigure(encoding="utf-8")
import pymupdf

positional, WM = [], None
argv = sys.argv[1:]
while argv:
    a = argv.pop(0)
    if a == "--skip-text":
        WM = argv.pop(0)
    else:
        positional.append(a)
pdf, tocfile, ocdir, outpath = positional[:4]

toc = json.load(open(tocfile, encoding="utf-8"))
entries = [e for e in toc["entries"] if e.get("pdf_page")]
toc_pages = toc["toc_pages"]
ocr = {}
for f in glob.glob(os.path.join(ocdir, "p*.json")):
    d = json.load(open(f, encoding="utf-8")); ocr[d["page"]] = d

doc = pymupdf.open(pdf)
n_links_removed = n_lines = 0
t0 = time.time()
for pno in range(1, doc.page_count + 1):
    page = doc[pno - 1]
    # 1) 删除扫描软件外链
    for link in page.get_links():
        if "camscanner" in (link.get("uri") or ""):
            page.delete_link(link); n_links_removed += 1
    # 2) 隐形文字层：字号按行高，宽度超出时水平压缩对齐
    d = ocr.get(pno)
    if d and d["bbox"]:
        bx0, by0, bx1, by1 = d["bbox"]
        sx = (bx1 - bx0) / d["iw"]; sy = (by1 - by0) / d["ih"]
        shape = page.new_shape()
        for l in d["lines"]:
            text = l["text"].strip()
            if not text or (WM and WM in text): continue
            x0 = bx0 + l["x0"] * sx; x1 = bx0 + l["x1"] * sx
            y0 = by0 + l["y0"] * sy; y1 = by0 + l["y1"] * sy
            fs = max(4.0, min((y1 - y0) * 1.05, 40.0))
            w = pymupdf.get_text_length(text, fontname="china-s", fontsize=fs)
            bw = max(x1 - x0, 1.0); morph = None
            if w > bw * 1.02:
                morph = (pymupdf.Point(x0, y1), pymupdf.Matrix(bw / w, 1))
            shape.insert_text(pymupdf.Point(x0, y1 - 0.12 * fs), text, fontsize=fs, fontname="china-s",
                              render_mode=3, morph=morph)
            n_lines += 1
        shape.commit(overlay=True)
    # 3) 目录页整行跳转
    if pno in toc_pages:
        for e in entries:
            if e["toc_page"] != pno or not d or not d["bbox"]: continue
            bx0, by0, bx1, by1 = d["bbox"]
            sx = (bx1 - bx0) / d["iw"]; sy = (by1 - by0) / d["ih"]
            rect = pymupdf.Rect(bx0 + e["x0"] * sx - 4, by0 + e["y0"] * sy - 3, page.rect.width - 30, by0 + e["y1"] * sy + 3)
            page.insert_link({"kind": pymupdf.LINK_GOTO, "from": rect & page.rect,
                              "page": e["pdf_page"] - 1, "to": pymupdf.Point(0, 0), "zoom": 0})
    if pno % 50 == 0:
        print(f"  {pno}/{doc.page_count}  {time.time()-t0:.0f}s", flush=True)

# 4) 书签：顶层“目录”置顶，层级不跳跃
bm = [[1, "目录", toc_pages[0]]] if toc_pages else []
bm += [[e["level"], e["title"], e["pdf_page"]] for e in entries]
bm.sort(key=lambda b: (b[2], b[0]))
bm = [b for b in bm if b[1] == "目录"] + [b for b in bm if b[1] != "目录"]
prev = 0; fixed = []
for lvl, title, p in bm:
    lvl = min(lvl, prev + 1); fixed.append([lvl, title, p]); prev = lvl
doc.set_toc(fixed)
doc.save(outpath, garbage=4, deflate=True)
print(f"完成: 书签 {len(fixed)}, 目录链接 {len(entries)}, 文字行 {n_lines}, 删除外链 {n_links_removed}, 用时 {(time.time()-t0)/60:.1f} min → {outpath}")
