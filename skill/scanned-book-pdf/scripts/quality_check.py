"""OCR 质量检测：逐页统计置信度、乱码比例、行数、图像清晰度，输出疑似问题页面清单（quality.json + 本地 HTML 缩略图清单）。
用法: python quality_check.py <ocr_dir> <pdf> <out_dir>
判定：正文页(行数≥8) 平均置信<0.70 / 低置信行>30% / 乱码>5% / 清晰度<60；短行多的页标注为“图表页”（非扫描模糊）。
"""
import sys, os, json, glob, re, base64
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")   # 屏蔽 OpenCV 读 JPEG2000 时的颜色空间告警
import numpy as np, cv2, pymupdf

ocdir, pdf, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
thumb_dir = os.path.join(out, "thumbs"); os.makedirs(thumb_dir, exist_ok=True)
OK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffefA-Za-z0-9\s,.;:!?()\[\]{}<>\-—–_/\\|@#$%^&*+=~`'\"“”‘’《》〈〉「」『』【】、，。；：？！…·°%‰±×÷≈≤≥≠∞α-ωΑ-Ω①-⑳]")
doc = pymupdf.open(pdf)
rows = []
for pno in range(1, doc.page_count + 1):
    page = doc[pno - 1]
    imgs = sorted(page.get_images(full=True), key=lambda x: x[2] * x[3], reverse=True)
    arr = cv2.imdecode(np.frombuffer(doc.extract_image(imgs[0][0])["image"], np.uint8), cv2.IMREAD_GRAYSCALE)
    sharp = float(cv2.Laplacian(cv2.resize(arr, (arr.shape[1] // 2, arr.shape[0] // 2)), cv2.CV_64F).var())
    f = os.path.join(ocdir, f"p{pno:04d}.json")
    if not os.path.exists(f):
        rows.append({"page": pno, "missing": True, "sharp": sharp}); continue
    lines = json.load(open(f, encoding="utf-8"))["lines"]
    texts = "".join(l["text"] for l in lines); nchar = max(len(texts), 1)
    garbled = sum(1 for ch in texts if not OK.match(ch)) / nchar
    scores = [l["score"] for l in lines] or [0]
    rows.append({"page": pno, "n": len(lines), "mean": float(np.mean(scores)),
                 "low": sum(1 for s in scores if s < 0.6) / max(len(scores), 1),
                 "garbled": garbled, "sharp": sharp, "chars": nchar,
                 "sample": " ".join(l["text"] for l in lines[:4])[:120]})
flags = {}
for r in rows:
    if r.get("missing"):
        flags[r["page"]] = ["未识别"]; continue
    reasons = []
    if r["n"] >= 8:
        chart = r["chars"] / r["n"] < 12   # 多为短行 → 图表/流程图页
        lab = "图表页小字识别可靠性低（非扫描模糊）" if chart else None
        if r["mean"] < 0.70: reasons.append(lab or "整体置信度低")
        if r["low"] > 0.30: reasons.append(lab or "低置信行多")
        if r["garbled"] > 0.05: reasons.append("疑似乱码")
        if r["sharp"] < 60: reasons.append("图像模糊")
    elif r["n"] > 0 and r["chars"] > 15 and r["mean"] < 0.6:
        reasons.append("少量文字且置信度低")
    elif r["n"] < 8 and r["chars"] < 40 and r["page"] > 14:
        reasons.append("文字极少（图表页，无法搜索）")
    if reasons: flags[r["page"]] = list(dict.fromkeys(reasons))
json.dump({"flags": flags, "stats": rows}, open(os.path.join(out, "quality.json"), "w", encoding="utf-8"), ensure_ascii=False)

def thumb(pno):
    path = os.path.join(thumb_dir, f"p{pno}.jpg")
    if not os.path.exists(path):
        doc[pno - 1].get_pixmap(matrix=pymupdf.Matrix(0.45, 0.45)).pil_save(path, format="JPEG", quality=70)
    return base64.b64encode(open(path, "rb").read()).decode()
html = ['<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>OCR 质量标记清单</title>',
        '<style>body{font-family:system-ui,"Microsoft YaHei";background:#f5f6f8;margin:0;padding:24px;color:#222}h1{font-size:22px}',
        '.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}.card{background:#fff;border-radius:10px;padding:10px;box-shadow:0 1px 4px rgba(0,0,0,.08)}',
        '.card img{width:100%;border-radius:6px;border:1px solid #eee}.t{font-size:13px;margin-top:8px;line-height:1.5}.pg{font-weight:600;color:#2b6cb0}.why{color:#c0392b;font-size:12px}.s{color:#777;font-size:12px}.ok{color:#27ae60}</style></head><body>',
        '<h1>OCR 质量标记清单（疑似模糊 / 无法识别页面）</h1>',
        f'<p class="s">共 {doc.page_count} 页，标记 {len(flags)} 页。判定依据：识别置信度、低置信行比例、乱码比例、图像清晰度。“图表页”为框内小字或表格数字，非扫描模糊。</p>']
if not flags: html.append('<p class="ok">未发现问题页面。</p>')
html.append('<div class="grid">')
st = {r["page"]: r for r in rows}
for p, why in flags.items():
    r = st[p]
    html.append(f'<div class="card"><img src="data:image/jpeg;base64,{thumb(p)}"><div class="t"><span class="pg">PDF 第 {p} 页</span> <span class="why">{"、".join(why)}</span><br>'
                f'<span class="s">清晰度 {r.get("sharp",0):.0f} · 行数 {r.get("n","-")} · 平均置信 {r.get("mean",0):.2f} · 乱码 {r.get("garbled",0)*100:.1f}%</span><br><span class="s">{r.get("sample","")}</span></div></div>')
open(os.path.join(out, "OCR质量标记清单.html"), "w", encoding="utf-8").write("\n".join(html) + "</div></body></html>")
print("flagged", len(flags), {p: w for p, w in list(flags.items())[:40]})
