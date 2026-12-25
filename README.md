# scan2book

把**扫描版 PDF 书**变成真正能用的电子书：能搜索、能复制、带三级书签，目录页可以点击跳转。

适用于手机扫描软件（CamScanner、扫描全能王等）生成的 PDF：每页只有一张图，没有文字层，也没有书签。

## 它做了什么

| 原来 | 处理后 |
| --- | --- |
| 只能一页页翻，找不到内容 | 全书可搜索、可复制（隐形文字层） |
| 几百页没有书签 | 章、节、小节三级书签 |
| 目录页的页码只是图片 | 点目录的任意一行，跳到对应正文页 |
| 每页右下角带着扫描软件的推广链接 | 链接移除，页面内容不变 |
| 不知道哪一页扫糊了 | 生成质量清单，标出疑似模糊、无法识别的页 |

原文件不会被修改，成品另存为新文件。

## 快速开始

需要 Python 3.10 或更高版本（在 3.13 上测试）。

```bash
pip install -r requirements.txt
python scan2book.py 我的书.pdf
```

一本 400 页左右的书，在普通办公电脑上约需 45–70 分钟（每页 6–10 秒）。中途中断没关系，重新运行同一条命令会从断点继续。

处理完成后得到：

- `我的书（书签+可搜索）.pdf`：成品。
- `我的书.work/`：工作目录。其中 `quality/OCR质量标记清单.html` 是质量清单，用浏览器打开可以查看被标记页面的缩略图和原因。

## 常用选项

```bash
python scan2book.py 我的书.pdf --out 成品.pdf --work 工作目录
python scan2book.py 我的书.pdf --skip-text "页面上的水印文字"          # 含该文字的行不写入文字层
python scan2book.py 我的书.pdf --overrides 修订.json                  # 人工修订目录，见下文
python scan2book.py 我的书.pdf --rescan 48:补拍1.jpg 282:补拍2.pdf   # 先用补拍页替换模糊页
python scan2book.py 我的书.pdf --processes 2 --threads 4              # 识别的并行进程数、每进程线程数
```

## 什么时候需要人工修订

程序会把目录里的每一条拿回正文页核对标题。多数书不需要干预。终端会列出“未能在目标页核对到标题”的条目，它们的位置通常仍然正确（标题里混入了识别杂字，或标题排成了两行），抽查即可。

确实需要修改时，写一个 JSON 文件交给 `--overrides`，四个键按需填写：

| 键 | 用途 |
| --- | --- |
| `title_overrides` | 修正书签标题里的识别错字 |
| `text_replace` | 对所有标题做片段替换 |
| `manual_extra` | 补录目录页整行漏识别的条目 |
| `manual_segs` | 目视页脚后，人工指定“PDF 页码与印刷页码”的对应分段 |

格式和示例见 [skill/scanned-book-pdf/references/overrides-example.json](skill/scanned-book-pdf/references/overrides-example.json)。

## 扫描件缺页

目录里的页码对不上正文时，程序会报告缺页区间，并把这些目录项指向缺页后的第一页。

拿到补齐后的新版 PDF，可以复用已有的识别结果，只识别新增的页：

```bash
python skill/scanned-book-pdf/scripts/align_pages.py 旧版.pdf 新版.pdf 我的书.work/ocr           # 先查看差异
python skill/scanned-book-pdf/scripts/align_pages.py 旧版.pdf 新版.pdf 我的书.work/ocr --apply   # 迁移识别结果
python scan2book.py 新版.pdf --work 我的书.work
```

## 给 AI 办公工具用

`skill/scanned-book-pdf/` 是一个 Agent Skill（流程说明加脚本）。支持 Agent Skills 的工具可以直接加载：把整个 `scanned-book-pdf` 文件夹放进工具的技能目录（例如 `.user_skills/` 或 `.claude/skills/`），**文件夹名保持 `scanned-book-pdf` 不变**（与 SKILL.md 里的 `name` 一致），然后对它说“给这本扫描版 PDF 加书签和文字层”。AI 会按说明分步执行，并在需要你补拍页面时告诉你页码。

## 工作原理

![处理流程](docs/flow.svg)

1. **识别**：逐页取出扫描图，用 RapidOCR 识别，记录每行文字和它的坐标。
2. **目录解析**：找出目录页，按“第X章、第X节、一、”这类格式识别层级和印刷页码。
3. **页码映射**：用正文页脚的页码，分段算出“印刷页码到 PDF 页码”的对应关系（缺页、重复页会让偏移发生变化），再把每条目录拿到目标页核对标题。
4. **写入**：按行坐标写入不可见的文字层；目录页每一行加上跳转链接；生成三级书签；移除扫描软件的推广链接。
5. **质量检测**：按识别置信度、乱码比例、图像清晰度标记疑似页面。图表页会单独标注，它不属于扫描模糊。

## 常见问题

**目录没识别出来，或者书签很少**
程序靠“右侧带页码的行”和“第X章、第X节”这类格式找目录。目录分栏、页码不在行尾，或章节标题不是这种格式的书，需要用 `--overrides` 补录。运行后终端会打印识别到的目录页和条目。

**速度慢**
默认 2 个进程、每个进程 4 线程。识别模型在启动时需要加载，前几页会慢一些。内存紧张的电脑可以用 `--processes 1`。

**哪些书效果不好**
竖排、繁体、公式和表格密集的书，识别率会下降。没有目录页的书无法自动生成书签，文字层和搜索不受影响。

## 许可

- 代码：MIT，可以自由使用、修改和分发。
- 文档（README、SKILL.md、docs/）：CC BY 4.0，转载请注明出处。

依赖库有自己的许可条款：PyMuPDF 为 AGPL-3.0，个人使用不受影响，集成进商业产品前请阅读其条款；RapidOCR 为 Apache-2.0。

## 相关项目

- [RapidOCR](https://github.com/RapidAI/RapidOCR)：识别引擎。
- [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)：识别模型的来源。
- [OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF)：基于 Tesseract 的 OCR 方案。
- [pdf.tocgen](https://github.com/Krasjet/pdf.tocgen)：为已有文字层的 PDF 生成书签。
