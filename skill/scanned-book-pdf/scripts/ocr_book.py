"""逐页提取扫描图 → RapidOCR → 每页一个 JSON（行文本、像素坐标、图像尺寸、页面放置框）。已有 JSON 的页自动跳过（可断点续跑）。
用法: python ocr_book.py <pdf> <out_dir> [页码列表，如 101-125,307；省略=全书]
环境变量 OCR_THREADS：每进程 ONNX 线程数（多进程并行时设 4）。
"""
import sys, os, json, time
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, cv2, pymupdf
NTHREADS = int(os.environ.get("OCR_THREADS", "0"))
import onnxruntime as rt
_SO = rt.SessionOptions
class _LimitedSO(_SO):
    def __init__(self):
        super().__init__()
        if NTHREADS > 0:
            self.intra_op_num_threads = NTHREADS
            self.inter_op_num_threads = 1
rt.SessionOptions = _LimitedSO
from rapidocr_onnxruntime import RapidOCR

pdf, outdir = sys.argv[1], sys.argv[2]
os.makedirs(outdir, exist_ok=True)
want = None
if len(sys.argv) > 3:
    want = set()
    for part in sys.argv[3].split(","):
        if "-" in part:
            a, b = part.split("-"); want.update(range(int(a), int(b) + 1))
        else:
            want.add(int(part))

doc = pymupdf.open(pdf)
ocr = RapidOCR()
t0 = time.time(); done = 0
print(f"start {doc.page_count} pages", flush=True)
for pno in range(1, doc.page_count + 1):
    out = os.path.join(outdir, f"p{pno:04d}.json")
    if os.path.exists(out) or (want is not None and pno not in want):
        continue
    page = doc[pno - 1]
    imgs = sorted(page.get_images(full=True), key=lambda x: x[2] * x[3], reverse=True)
    data = doc.extract_image(imgs[0][0])
    arr = cv2.imdecode(np.frombuffer(data["image"], np.uint8), cv2.IMREAD_COLOR)
    ih, iw = arr.shape[:2]
    bbox = None   # 主图在页面上的放置框
    for b in page.get_text("dict")["blocks"]:
        if b["type"] == 1 and abs(b["width"] - iw) <= 2 and abs(b["height"] - ih) <= 2:
            bbox = list(b["bbox"]); break
    res, _ = ocr(arr)
    lines = []
    for box, text, score in (res or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        lines.append({"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys),
                      "text": text, "score": float(score)})
    json.dump({"page": pno, "iw": iw, "ih": ih, "bbox": bbox, "rect": list(page.rect), "lines": lines},
              open(out, "w", encoding="utf-8"), ensure_ascii=False)
    done += 1
    if done % 20 == 0:
        el = time.time() - t0
        print(f"{pno}/{doc.page_count}  {el/done:.2f}s/page  elapsed {el/60:.1f}min", flush=True)
print(f"DONE {done} pages in {(time.time()-t0)/60:.1f} min", flush=True)
