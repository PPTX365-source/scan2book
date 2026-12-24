"""解析目录页 OCR → 目录清单（层级/标题/印刷页码），用页脚页码分段建立“印刷页码→PDF页”映射，并逐条到目标页按标题校验。
用法: python parse_toc.py <ocr_dir> <pdf> <out_toc.json> [overrides.json]
overrides.json 可选键：
  title_overrides: {"OCR错标题": "正确标题"}        # 键为脚本清洗后的标题（节号后带空格、无引号）
  text_replace:   [["旧片段","新片段"], ...]
  manual_extra:   [{"anchor":"锚点标题前缀","title":"补录标题","level":1,"printed":203}]   # 目录行整行漏识别
  manual_segs:    [[lo_pdf,hi_pdf,offset], ...]     # 目视页脚确认后的人工分段
输出 toc json：toc_pages / entries(level,title,printed,pdf_page,verified,missing,toc_page,x0,y0,x1,y1) / segs / gaps
"""
import sys, os, json, re, glob
sys.stdout.reconfigure(encoding="utf-8")
from collections import Counter
import numpy as np, cv2, pymupdf

ocdir, pdf, out_json = sys.argv[1:4]
OV = json.load(open(sys.argv[4], encoding="utf-8")) if len(sys.argv) > 4 else {}
pages = {}
for f in sorted(glob.glob(os.path.join(ocdir, "p*.json"))):
    d = json.load(open(f, encoding="utf-8")); pages[d["page"]] = d

CN_NUM = "一二三四五六七八九十"
RE_CHAP = re.compile(r"^第[%s]+章" % CN_NUM)
RE_SEC = re.compile(r"^第[%s]+节" % CN_NUM)
RE_L3 = re.compile(r"^[（(]?[%s]+[)）、]" % CN_NUM)
RE_PAGENO = re.compile(r"[.·・…\s:：\-—–]*(\d{1,3})\s*$")
RE_FOOT = re.compile(r"\s*[—\-–－_一]+[\s]*([1-9]\d{0,2})[\s]*[—\-–－_一]+\s*")
def norm(s):
    return re.sub(r"[\s·‧・･.．。,，、（）()「」“”\"'《》〈〉\-—–_|:：]", "", s)

# 1. 目录页：右侧带页码的行 ≥8 的页，取从首个候选起的连续段；再向前补判“有目录页眉且含多条标题”的页（页码列漏识别）
_src = pymupdf.open(pdf)
cands = []
for pno, d in pages.items():
    n = sum(1 for l in d["lines"] if l["x0"] > d["iw"] * 0.78 and RE_PAGENO.search(l["text"]))
    if n >= 8:
        cands.append(pno)
cands.sort()
toc_pages = []
for p in cands:
    if not toc_pages or p == toc_pages[-1] + 1:
        toc_pages.append(p)
    else:
        break
while toc_pages and (toc_pages[0] - 1) in pages:
    p0 = toc_pages[0] - 1; d0 = pages[p0]
    has_head = any(l["text"].strip() == "目录" and l["y0"] < d0["ih"] * 0.1 for l in d0["lines"])
    n_title = sum(1 for l in d0["lines"] if RE_CHAP.match(l["text"]) or RE_SEC.match(l["text"]) or RE_L3.match(l["text"]))
    if has_head and n_title >= 5:
        toc_pages.insert(0, p0); print("补判目录页:", p0)
    else:
        break
print("目录页:", toc_pages)
body_start = max(toc_pages) + 1 if toc_pages else 1

# 缺页码的行：裁剪右侧区域放大后重新识别
_ocr = None
def reocr_right(pno, y0, y1):
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    d = pages[pno]
    imgs = sorted(_src[pno - 1].get_images(full=True), key=lambda x: x[2] * x[3], reverse=True)
    arr = cv2.imdecode(np.frombuffer(_src.extract_image(imgs[0][0])["image"], np.uint8), cv2.IMREAD_COLOR)
    crop = arr[max(0, int(y0) - 6):int(y1) + 6, int(d["iw"] * 0.70):]
    crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    res, _ = _ocr(crop)
    best = None
    for box, text, score in (res or []):
        m = re.search(r"(\d{1,3})\s*$", text.replace("·", "").replace(".", "").replace(" ", ""))
        if m and (best is None or box[0][0] > best[0]):
            best = (box[0][0], int(m.group(1)))
    return best[1] if best else None

# 2. 解析目录条目（同一行的多个识别块先按纵坐标合并）
entries = []
for pno in toc_pages:
    d = pages[pno]
    lines = sorted(d["lines"], key=lambda l: (l["y0"], l["x0"]))
    rows = []
    for l in lines:
        yc = (l["y0"] + l["y1"]) / 2
        for r in rows:
            if abs(r["yc"] - yc) < (r["h"] + (l["y1"] - l["y0"])) * 0.35:
                r["items"].append(l)
                r["yc"] = sum((i["y0"] + i["y1"]) / 2 for i in r["items"]) / len(r["items"])
                break
        else:
            rows.append({"yc": yc, "h": l["y1"] - l["y0"], "items": [l]})
    rows.sort(key=lambda r: r["yc"])
    for r in rows:
        items = sorted(r["items"], key=lambda i: i["x0"])
        pageno = None; title_parts = []
        for i in items:
            m = RE_PAGENO.search(i["text"])
            if pageno is None and i["x0"] > d["iw"] * 0.78 and m:
                pageno = int(m.group(1))
            else:
                title_parts.append(i)
        if pageno is None and title_parts:
            m = RE_PAGENO.search(title_parts[-1]["text"])
            if m and m.group(1):
                pageno = int(m.group(1))
                title_parts[-1] = dict(title_parts[-1], text=title_parts[-1]["text"][:m.start()])
        if pageno is None and title_parts:
            pageno = reocr_right(pno, min(i["y0"] for i in items), max(i["y1"] for i in items))
        if not title_parts:
            continue
        if pageno is None:
            pageno = 0   # 占位，稍后按标题在上下条页码之间试配
        title = "".join(t["text"] for t in title_parts)
        title = re.sub(r"[\s·‧・･.．。…:：]+$", "", title).strip()
        x0 = min(t["x0"] for t in title_parts); y0 = min(t["y0"] for t in title_parts)
        x1 = max(t["x1"] for t in items); y1 = max(t["y1"] for t in title_parts)
        if RE_CHAP.match(title): lvl = 1
        elif RE_SEC.match(title): lvl = 2
        elif RE_L3.match(title): lvl = 3
        else: lvl = 1 if x0 < 220 else (2 if x0 < 300 else 3)
        t = norm(title)
        if not (RE_CHAP.match(title) or RE_SEC.match(title) or RE_L3.match(title)
                or re.match(r"^(参考文献|附录|附表|后记|索引|模拟试题)", title)):
            continue  # 页眉等非目录行
        m3 = re.match(r"^([%s]+)[、,，]\s*(.+)$" % CN_NUM, title)
        if lvl == 1:
            t = re.sub(r"^(第[%s]+章)(.+)$" % CN_NUM, r"\1 \2", t)
        elif lvl == 2:
            t = re.sub(r"^(第[%s]+节)(.+)$" % CN_NUM, r"\1 \2", t)
        elif m3:
            t = m3.group(1) + "、" + norm(m3.group(2))
        elif re.match(r"^[%s]+" % CN_NUM, t) and not re.match(r"^[%s]+、" % CN_NUM, t):
            if re.match(r"^(十[%s]|二十)" % CN_NUM, t):
                t = re.sub(r"^(十[%s]|二十)(.+)$" % CN_NUM, r"\1、\2", t)
            else:
                t = re.sub(r"^(.)(.+)$", r"\1、\2", t)
        if lvl in (1, 2):
            t = re.sub(r"^(第[%s]+[章节])\s*[\d·‧・･.．]+\s*(\D)", r"\1 \2", t)
            t = re.sub(r"\d{1,3}$", "", t).strip()
        elif lvl == 3:
            t = re.sub(r"\d{1,3}$", "", t).strip()
        t = OV.get("title_overrides", {}).get(t, t)
        for a, b in OV.get("text_replace", []):
            t = t.replace(a, b)
        entries.append({"toc_page": pno, "level": lvl, "title": t, "raw": title,
                        "printed": pageno, "x0": x0, "y0": y0, "x1": x1, "y1": y1})
for new in OV.get("manual_extra", []):
    if not any(e["title"] == new["title"] for e in entries):
        idx = next((i for i, e in enumerate(entries) if e["title"].startswith(new["anchor"])), None)
        if idx:
            prev = entries[idx - 1]; nxt = entries[idx]
            entries.insert(idx, dict(new, toc_page=nxt["toc_page"], raw="[人工补录]", x0=nxt["x0"], x1=nxt["x1"],
                                     y0=prev["y1"], y1=nxt["y0"]))
            print("人工补录目录项:", new["title"])
print(f"目录条目: {len(entries)}  (L1={sum(e['level']==1 for e in entries)}, L2={sum(e['level']==2 for e in entries)}, L3={sum(e['level']==3 for e in entries)})")

# 3. 页脚页码 → 分段偏移（必须带破折号，避免把正文数字当页码）；偏移完全相同才并段，±1 容差会吞掉 1 页缺页
pairs = []
for pno, d in pages.items():
    if pno < body_start: continue
    for l in d["lines"]:
        if l["y0"] > d["ih"] * 0.90:
            m = RE_FOOT.fullmatch(l["text"])
            if m: pairs.append((pno, int(m.group(1))))
pairs.sort()
segs = []
for p, k in pairs:
    diff = p - k
    if segs and diff == segs[-1]["off"] and p - segs[-1]["end"] <= 6:
        s = segs[-1]; s["end"] = p; s["n"] += 1; s["offs"].append(diff)
    else:
        segs.append({"start": p, "end": p, "off": diff, "n": 1, "offs": [diff]})
segs = [s for s in segs if s["n"] >= 3]
for s in segs:
    s["off"] = Counter(s["offs"]).most_common(1)[0][0]
for i, s in enumerate(segs):
    s["lo"] = body_start if i == 0 else (segs[i - 1]["end"] + s["start"]) // 2 + 1
    s["hi"] = max(pages) if i == len(segs) - 1 else (s["end"] + segs[i + 1]["start"]) // 2
print("偏移分段:", [(s["lo"], s["hi"], s["off"], s["n"]) for s in segs])
if OV.get("manual_segs"):
    segs = [{"lo": a, "hi": b, "off": o, "n": 0} for a, b, o in OV["manual_segs"]]
    print("人工修订分段:", segs)
gaps = []   # 缺页区间(印刷页)：前后段偏移跳变即缺页，跳到后段第一页
for a, b in zip(segs, segs[1:]):
    g0 = a["hi"] - a["off"] + 1; g1 = b["lo"] - b["off"] - 1
    if g1 >= g0: gaps.append((g0, g1, b["lo"]))
print("缺页区间(印刷页→跳转到的PDF页):", gaps)

# 4. 映射 + 校验
import difflib
def page_lines(pno):
    return [norm(l["text"]) for l in pages[pno]["lines"]] if pno in pages else []
def fuzzy_hit(probe, pno):
    txt = "".join(page_lines(pno))
    if probe in txt: return True
    for ln in page_lines(pno):
        if len(ln) >= len(probe) - 1 and difflib.SequenceMatcher(None, probe, ln[:len(probe)]).ratio() >= 0.7:
            return True
    return False
def find_pdf_all(printed):
    res = []
    for s in segs:
        c = printed + s["off"]
        if s["lo"] <= c <= s["hi"]: res.append((c, False))
    if res:
        footer = dict(pairs)
        res.sort(key=lambda x: footer.get(x[0]) != printed)   # 重复扫描页：优先页脚精确匹配
        return res
    for g0, g1, jump in gaps:
        if g0 <= printed <= g1: return [(jump, True)]
    return [(None, True)]
def find_pdf(printed): return find_pdf_all(printed)[0]
def title_hit(e, printed):
    c, _ = find_pdf(printed)
    if not c: return None
    keyt = norm(e["title"]); probe = keyt[:6] if e["level"] < 3 else keyt[:5]
    for p in (c, c + 1, c - 1):
        if p in pages and probe and fuzzy_hit(probe, p): return p
    return None

# 目录页码必须单调不减；倒退的视为误读，在前后正确页码之间按标题重新定位（优先精确命中）
def fix_monotonic(entries, hit_fn):
    bad = 0
    for i, e in enumerate(entries):
        prev_p = next((x["printed"] for x in reversed(entries[:i]) if not x.get("bad")), 0)
        if e["printed"] >= prev_p: continue
        nxt = next((x["printed"] for x in entries[i + 1:] if not x.get("bad") and x["printed"] > prev_p), prev_p + 80)
        found = loose = None
        for cand in range(prev_p, min(nxt, prev_p + 120) + 1):
            hit = hit_fn(e, cand); c, _ = find_pdf(cand)
            if hit is not None and hit == c: found = cand; break
            if hit is not None and loose is None: loose = cand
        found = found if found is not None else loose
        e["bad"] = True
        if found is not None:
            e["printed"] = found; del e["bad"]
        else:
            bad += 1
    return bad
for i, e in enumerate(entries):   # 丢失页码：在上一条/下一条页码之间逐页试配
    if e["printed"]: continue
    prev_p = next((x["printed"] for x in reversed(entries[:i]) if x["printed"]), 1)
    next_p = next((x["printed"] for x in entries[i + 1:] if x["printed"]), prev_p)
    chosen = loose = None
    for cand in range(prev_p, min(next_p, prev_p + 60) + 1):
        hit = title_hit(e, cand)
        if hit is not None and hit == find_pdf(cand)[0]: chosen = cand; break
        if hit is not None and loose is None: loose = cand
    chosen = chosen if chosen is not None else loose
    e["printed"] = chosen if chosen is not None else prev_p
    e["guessed_page"] = chosen is None
n_bad = fix_monotonic(entries, title_hit)
print(f"页码倒退(误读)条目修正失败: {n_bad}")

for e in entries:
    cands = find_pdf_all(e["printed"])
    c, missing = cands[0]
    for cc, mm in cands:
        if title_hit(e, e["printed"]) is not None and dict(pairs).get(cc) == e["printed"]:
            c, missing = cc, mm
    # 页码可能丢了首位“1”（148→48）
    if e["printed"] < 100 and title_hit(e, e["printed"]) is None and title_hit(e, e["printed"] + 100) is not None:
        e["printed"] += 100; c, missing = find_pdf(e["printed"])
    e["pdf_page"] = c; e["missing"] = missing
    ok = False
    if c:
        keyt = norm(e["title"]); probe = keyt[:6] if e["level"] < 3 else keyt[:5]
        for p in (c, c + 1, c - 1):
            if p in pages and probe and fuzzy_hit(probe, p):
                ok = True
                if p != c and e["level"] == 1: e["pdf_page"] = p   # 章首页可能落在下一页
                break
    e["verified"] = ok
    if not ok and not missing:   # 页码被读成相邻数字（99→98）：±2 内按标题精确命中修正
        for dlt in (1, -1, 2, -2):
            cand = e["printed"] + dlt; hit = title_hit(e, cand)
            if hit is not None and hit == find_pdf(cand)[0]:
                e["printed"] = cand; e["pdf_page"] = hit; e["verified"] = True; break

unver = [e for e in entries if not e["verified"]]
miss_entries = [e for e in entries if e["missing"]]
print(f"缺页目录项: {len(miss_entries)}; 未校验到标题: {len(unver)}")
for e in unver[:60]:
    print("  ?", e["level"], e["title"], "印刷", e["printed"], "→pdf", e["pdf_page"], "(缺页)" if e["missing"] else "", "<" + e.get("raw", "") + ">" if e.get("raw") else "")
json.dump({"toc_pages": toc_pages, "entries": entries, "segs": segs, "gaps": gaps},
          open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("saved", out_json)
