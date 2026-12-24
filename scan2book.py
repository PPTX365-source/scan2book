#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""scan2book：把扫描版 PDF 书加工成能搜索、能复制、带书签的电子书（一条命令）。

用法：
  python scan2book.py 书.pdf
  python scan2book.py 书.pdf --work 工作目录 --out 成品.pdf
  python scan2book.py 书.pdf --skip-text "水印文字" --overrides 修订.json
  python scan2book.py 书.pdf --rescan 48:补拍1.jpg 282:补拍2.pdf    （先用补拍页替换模糊页）

流程：逐页识别 → 解析目录并建立页码映射 → 写入书签 / 目录跳转 / 隐形文字层 → 质量检测。
已有的识别结果会自动复用，中途中断后重新运行同一条命令即可从断点继续。原文件不会被修改。
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "skill", "scanned-book-pdf", "scripts")


def run(script, *args):
    """运行一个步骤脚本，日志原样输出。"""
    args = [str(a) for a in args]
    print(f"\n$ python {script} " + " ".join(args), flush=True)
    return subprocess.call([sys.executable, os.path.join(SCRIPTS, script)] + args)


def page_ranges(pages):
    """把页码列表合并成 1-50,61 这种形式。"""
    parts, start, prev = [], pages[0], pages[0]
    for p in pages[1:]:
        if p == prev + 1:
            prev = p
            continue
        parts.append(f"{start}-{prev}" if start != prev else str(start))
        start = prev = p
    parts.append(f"{start}-{prev}" if start != prev else str(start))
    return ",".join(parts)


def main():
    ap = argparse.ArgumentParser(
        description="把扫描版 PDF 书加工成能搜索、能复制、带书签的电子书。",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("pdf", help="扫描版 PDF 的路径")
    ap.add_argument("--work", help="工作目录（识别结果、目录表、质量清单），默认：原文件所在目录/<书名>.work")
    ap.add_argument("--out", help="成品 PDF 路径，默认：原文件所在目录/<书名>（书签+可搜索）.pdf")
    ap.add_argument("--skip-text", help="含此文字的行不写入文字层，例如页面上的水印")
    ap.add_argument("--overrides", help="目录修订表 JSON，格式见 skill/scanned-book-pdf/references/overrides-example.json")
    ap.add_argument("--rescan", nargs="+", metavar="页码:文件",
                    help="先用补拍的扫描 PDF 或图片替换指定页，再处理；可写多组，如 48:补拍1.jpg 282:补拍2.pdf")
    ap.add_argument("--processes", type=int, default=2, help="识别时的并行进程数，默认 2")
    ap.add_argument("--threads", type=int, default=4, help="每个识别进程的线程数，默认 4")
    a = ap.parse_args()

    import pymupdf

    pdf = os.path.abspath(a.pdf)
    if not os.path.exists(pdf):
        sys.exit(f"找不到文件：{pdf}")
    stem = os.path.splitext(os.path.basename(pdf))[0]
    folder = os.path.dirname(pdf)
    work = os.path.abspath(a.work or os.path.join(folder, stem + ".work"))
    out = os.path.abspath(a.out or os.path.join(folder, stem + "（书签+可搜索）.pdf"))
    if os.path.normcase(out) == os.path.normcase(pdf):
        sys.exit("成品不能覆盖原文件，请用 --out 指定另一个路径")
    ocdir = os.path.join(work, "ocr")
    os.makedirs(ocdir, exist_ok=True)
    src = pdf
    t0 = time.time()

    if a.rescan:
        print("== 替换补拍页 ==")
        src = os.path.join(work, "patched.pdf")
        if run("rescan_replace.py", pdf, src, ocdir, *a.rescan) != 0:
            sys.exit("替换补拍页失败，请查看上面的错误信息")

    n = pymupdf.open(src).page_count
    print(f"== 1/4 逐页识别（共 {n} 页） ==", flush=True)
    todo = [p for p in range(1, n + 1) if not os.path.exists(os.path.join(ocdir, f"p{p:04d}.json"))]
    if not todo:
        print("已有全部识别结果，跳过")
    else:
        procs = max(1, min(a.processes, len(todo)))
        env = dict(os.environ, OCR_THREADS=str(a.threads))
        size = math.ceil(len(todo) / procs)
        running = []
        for i in range(procs):
            part = todo[i * size:(i + 1) * size]
            if part:
                running.append(subprocess.Popen(
                    [sys.executable, os.path.join(SCRIPTS, "ocr_book.py"), src, ocdir, page_ranges(part)], env=env))
        if any(p.wait() for p in running):
            sys.exit("识别过程出错（见上面的错误信息）；排除问题后重新运行，会从断点继续")

    print("\n== 2/4 解析目录、建立页码映射 ==", flush=True)
    tocfile = os.path.join(work, "toc.json")
    if run("parse_toc.py", ocdir, src, tocfile, *([a.overrides] if a.overrides else [])) != 0:
        sys.exit("目录解析失败，请查看上面的错误信息")
    toc = json.load(open(tocfile, encoding="utf-8"))
    if not toc.get("toc_pages"):
        sys.exit("没有找到目录页：这本书的目录格式可能不被支持，请查看 toc.json 和 OCR 结果后用 --overrides 处理")

    print("\n== 3/4 写入书签、目录跳转、文字层 ==", flush=True)
    if run("write_pdf.py", src, tocfile, ocdir, out, *(["--skip-text", a.skip_text] if a.skip_text else [])) != 0:
        sys.exit("写入成品失败，请查看上面的错误信息")

    print("\n== 4/4 质量检测 ==", flush=True)
    qdir = os.path.join(work, "quality")
    if run("quality_check.py", ocdir, src, qdir) != 0:
        sys.exit("质量检测失败，请查看上面的错误信息")
    flags = json.load(open(os.path.join(qdir, "quality.json"), encoding="utf-8"))["flags"]

    linked = [e for e in toc["entries"] if e.get("pdf_page")]
    unverified = [e for e in linked if not e.get("verified")]
    gaps = [e for e in linked if e.get("missing")]
    print(f"\n完成，用时 {(time.time() - t0) / 60:.0f} 分钟")
    print(f"  成品 PDF：{out}")
    print(f"  书签 {len(linked) + 1} 条（含“目录”），目录跳转 {len(linked)} 条")
    print(f"  质量清单：{os.path.join(qdir, 'OCR质量标记清单.html')}（标记 {len(flags)} 页，用浏览器打开）")
    if gaps:
        print(f"  注意：{len(gaps)} 条目录项对应的正文页缺失（扫描件缺页），已指向缺页后的第一页")
    if unverified:
        print(f"  提醒：{len(unverified)} 条目录项未能在目标页核对到标题，位置通常仍然正确，建议抽查：")
        for e in unverified[:8]:
            print(f"    PDF 第 {e.get('pdf_page')} 页  {e.get('title')}")
        if len(unverified) > 8:
            print(f"    ……其余见 {tocfile}")


if __name__ == "__main__":
    main()
