"""补拍页替换：用手机扫描 PDF/图片替换原 PDF 指定页的主扫描图，重新 OCR 并覆盖对应页的 OCR 结果，另存新 PDF。
用法: python rescan_replace.py <pdf> <out_pdf> <ocr_dir> <页码:扫描文件> [<页码:扫描文件> ...]
扫描文件可为单页 PDF 或图片（jpg/png）。替换页会去掉原页文字层（含水印文字行），其余页不变。
"""
import sys, os, json
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, cv2, pymupdf
pdf, out_pdf, ocdir, *pairs = sys.argv[1:]
os.makedirs(os.path.dirname(os.path.abspath(out_pdf)), exist_ok=True)
from rapidocr_onnxruntime import RapidOCR
ocr = RapidOCR()
doc = pymupdf.open(pdf)
for pair in pairs:
    pno_s, scan_path = pair.split(":", 1); pno = int(pno_s)
    page = doc[pno - 1]
    imgs = sorted(page.get_images(full=True), key=lambda x: x[2] * x[3], reverse=True)
    rects = page.get_image_rects(imgs[0][0])
    assert rects, f"p{pno}: 主图无放置框"
    rect = rects[0]
    if scan_path.lower().endswith(".pdf"):
        sd = pymupdf.open(scan_path)
        simgs = sorted(sd[0].get_images(full=True), key=lambda x: x[2] * x[3], reverse=True)
        arr = cv2.imdecode(np.frombuffer(sd.extract_image(simgs[0][0])["image"], np.uint8), cv2.IMREAD_COLOR)
    else:
        arr = cv2.imdecode(np.frombuffer(open(scan_path, "rb").read(), np.uint8), cv2.IMREAD_COLOR)
    ih, iw = arr.shape[:2]
    if ih > imgs[0][3] * 1.15:   # 等比缩到与原图相近尺度，保持识别尺度一致
        arr = cv2.resize(arr, (int(iw * imgs[0][3] / ih), imgs[0][3]), interpolation=cv2.INTER_AREA)
        ih, iw = arr.shape[:2]
    page.add_redact_annot(rect)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    s = min(rect.width / iw, rect.height / ih); w, h = iw * s, ih * s
    new_rect = pymupdf.Rect(rect.x0 + (rect.width - w) / 2, rect.y0 + (rect.height - h) / 2,
                            rect.x0 + (rect.width + w) / 2, rect.y0 + (rect.height + h) / 2)
    ok, enc = cv2.imencode(".jpg", arr, [cv2.IMWRITE_JPEG_QUALITY, 88])
    page.insert_image(new_rect, stream=enc.tobytes())
    res, _ = ocr(arr); lines = []
    for box, text, score in (res or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        lines.append({"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys), "text": text, "score": float(score)})
    out = os.path.join(ocdir, f"p{pno:04d}.json")
    if os.path.exists(out) and not os.path.exists(out + ".bak"):
        os.replace(out, out + ".bak")
    json.dump({"page": pno, "iw": iw, "ih": ih, "bbox": list(new_rect), "rect": list(page.rect), "lines": lines},
              open(out, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"p{pno}: 新图 {iw}x{ih}, OCR 行 {len(lines)}, 首行: {[l['text'] for l in lines[:3]]}")
doc.save(out_pdf, garbage=3, deflate=True)
print("saved", out_pdf)
