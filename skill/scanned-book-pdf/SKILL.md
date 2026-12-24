---
name: scanned-book-pdf
description: 把纯扫描版 PDF 书（如 CamScanner 扫描的教材，每页只有图片、没有文字层和书签）加工成可用的电子书：全书 OCR 隐形文字层（可搜索/复制）、三级目录书签（章/节/一、）、目录页整行点击跳转、删除扫描软件外链、OCR 质量检测并生成“模糊/无法识别页”标记清单，以及用补拍页或更新版 PDF 替换/补齐页面。当用户提到扫描版 PDF 加书签、加目录跳转、补 OCR 文字层、让扫描书可搜索、标记模糊页、替换补拍页、补缺页时使用。
---

# 扫描版 PDF 书加工（书签 + 目录跳转 + OCR 文字层）

流程：调研现状 → OCR 全书（断点续跑）→ 解析目录并建立页码映射 → 写入成品 → 质量检测 → 交付与后续补页。
全程**不修改原文件**，成品另存（文件名加“书签+可搜索”）。用户要求先给方案再执行时，先完成“调研现状”再汇报。
仓库根目录的 `scan2book.py` 可以一条命令跑完第 2–5 步；需要逐页干预、或要人工修订目录时，按下面的分步方式执行。

依赖：`pip install pymupdf rapidocr_onnxruntime onnxruntime opencv-python numpy`。

## 1. 调研现状（决定方案，几分钟）

用 PyMuPDF 看前几页和书末：
- 每页几张图、是否有文字层（`page.get_text()`）、是否已有书签（`doc.get_toc()`）、有哪些链接（`page.get_links()`）。
- CamScanner 典型结构：每页 1 张主扫描图（约 2000×3000）+ 1 个小 logo 图 + 1 行可见水印文字 + 右下角 1 个 `camscanner.com` URI 链接，无文字层、无书签。
- 画出“PDF 页 → 印刷页码”的页脚对应关系（取页脚行 OCR），**先确认是否缺页**，这是后面所有映射的基础。

选型参考（GitHub 上的现成项目）：PaddleOCR / RapidOCR 识别强但不管书签；OCRmyPDF（Tesseract）中文弱、不生成书签；pdf.tocgen 需要已有文字层。没有能一步到位的项目，自建 PyMuPDF + RapidOCR 流水线即可。

## 2. OCR 全书

```bash
# 两个进程并行，每进程 4 线程（实测最优：约 6.4 s/页合计；线程数再多反而更慢，GPU 在 CPU 被占满时无收益）
OCR_THREADS=4 python scripts/ocr_book.py book.pdf work/ocr
```
- 已有 `pNNNN.json` 的页自动跳过，可随时中断续跑。
- 输出每页 JSON：行文本、像素坐标、图像宽高、主图在页面上的放置框 `bbox`（写文字层时按它换算坐标）。
- 1400 页约 2 小时量级，后台运行，期间可先处理已完成的书。

## 3. 解析目录 + 页码映射（最费心的环节）

```bash
python scripts/parse_toc.py work/ocr book.pdf work/toc.json [overrides.json]
```
脚本已内置的处理及背后的坑：
- **目录页识别**：右侧带页码的行 ≥8 判为目录页，只取首个连续段（书末索引页也像目录页，不能全收）；再向前补判“有‘目录’页眉且含 ≥5 条章节标题”的页（页码列常整体漏识别）。
- **同一行多个识别块先合并**：章号和标题常被拆成两块。
- **只认“第X章/第X节/一、/参考文献”等格式**，否则页眉行（书名、版次）会混进来。
- **页脚页码必须带破折号**（`— 35 —`），否则正文数字会被当页码。
- **偏移分段**：印刷页码与 PDF 页码的偏移会因缺页/重复扫描页而跳变，必须分段；并段条件是偏移**完全相等**，±1 容差会把“缺 1 页”吞掉。
- **缺页区间**：前后段偏移跳变处即缺页，区间内目录项指向缺页后的第一页并标 `missing`，交付时必须告知用户。
- **页码丢失/误读**：单个“1”等丢页码时，在上下条页码之间逐页按标题试配；页码倒退时视为误读重新定位；148 被读成 48 时尝试 +100；99 被读成 98 时在 ±2 内按标题精确修正。所有重新定位都**优先“标题精确落在该页”**，±1 命中只作兜底。
- **校验**：每条目录项映射到 PDF 页后，在该页及 ±1 页 OCR 文本中模糊匹配标题。打印的 `?` 条目要逐条看：多数是 OCR 混入杂字（如“第三节 手我国的…”）或标题被拆行，位置本身正确。
- **overrides.json**（可选）：`title_overrides` 修 OCR 错字标题；`manual_extra` 补整行漏识别的目录项（如第十一章标题）；`manual_segs` 在页脚漏读导致分段不准时人工指定。详见 `references/overrides-example.json`。

必须人工复核：用脚本列出全部条目，检查章/节序号是否连续、标题是否有杂字、层级是否合理。原书目录本身的排版错误（如两个“第三节”）按实际改正并在交付时说明。

## 4. 写入成品

```bash
python scripts/write_pdf.py book.pdf work/toc.json work/ocr "out/书名（书签+可搜索）.pdf" [--skip-text 水印文字]
```
- 隐形文字层：`insert_text(render_mode=3, fontname="china-s")`，字号按行高，宽度超出时用 `morph` 水平压缩对齐原文，保证选中复制时位置正确。
- 目录页每条加整行矩形 `LINK_GOTO` 链接；删除 `camscanner` 外链；`set_toc` 三级书签（顶层加“目录”书签，层级不跳跃）；`save(garbage=4, deflate=True)`。
- 自检：书签数、目录链接数、外链是否为 0、随机页 `get_text()` 是否可读、抽几条书签看落页标题。

## 5. 质量检测与补页

```bash
python scripts/quality_check.py work/ocr book.pdf work/qc      # 生成 quality.json + OCR质量标记清单.html
```
- 阈值按经验设定：正文页平均置信 <0.70、低置信行 >30%、乱码 >5%、清晰度 <60；短行居多的页标注“图表页（非扫描模糊）”，避免让用户白跑一趟。
- 真正需要用户补拍的是“扫描发虚”的页；带圈序号①②、图表小字导致的低分不是扫描问题。
- 质量清单是一个本地 HTML 文件，把文件路径告诉用户，由用户用浏览器打开查看。

补拍页替换（用户发来手机扫描 PDF/图片）：
```bash
python scripts/rescan_replace.py book.pdf work/book_patched.pdf work/ocr 48:scan1.pdf 282:scan2.pdf
# 然后用 book_patched.pdf 重新执行第 4 步写出成品
```
替换页会去掉原页的文字层（含水印行），其余页不动。替换前打印新图 OCR 首行，与目标页内容核对，防止文件与页码对应错位。

更新版补缺页（用户发来补齐后的新版 PDF）：
```bash
python scripts/align_pages.py old.pdf new.pdf work/ocr            # 先看：补入页、被替换页、偏移变化
python scripts/align_pages.py old.pdf new.pdf work/ocr --apply     # 把已有 OCR 结果迁移到新页码
python scripts/ocr_book.py new.pdf work/ocr                        # 只识别新增页
```
然后重跑第 3、4 步（去掉为缺页设置的 `manual_segs`）。新版页数应等于旧版页数 + 缺页数，否则要查重复页/被替换页。

## 交付

- 把成品 PDF 的路径和质量清单告诉用户；汇报要点：页数、书签数、目录跳转数、缺页情况、对原书目录的修正、需补拍页面、水印文字是否保留。
- 用户后续补页时沿用同一工作目录（OCR 结果可复用），不要从头重跑。
