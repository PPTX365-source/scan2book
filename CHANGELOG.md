# Changelog

## v1.0.0 — 2026-12-25

首个公开版本。

- 一条命令跑完：`python scan2book.py 书.pdf`（识别 → 目录解析 → 写入 → 质检），原文件不修改
- 隐形文字层：按行坐标写入，全书可搜索、可复制
- 三级书签（章 / 节 / 一、）+ 目录页整行点击跳转
- 目录解析与页码映射：偏移分段、缺页检测、标题回核，支持 `--overrides` 人工修订
- 质量检测：标记疑似模糊 / 无法识别页，生成 HTML 质量清单
- 补页工具：`--rescan` 用补拍页替换模糊页；`align_pages.py` 复用旧识别结果迁移到新版 PDF
- 移除扫描软件推广链接
- Agent Skill（`skill/scanned-book-pdf/`）可供支持 Agent Skills 的工具直接加载
