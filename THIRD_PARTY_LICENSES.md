# 第三方组件许可证（MathArchive 公开发行版）

> 本清单仅登记**随本仓库实际分发**的第三方组件。许可证全文见各组件随附文件；
> 未随仓库分发的运行时/开发期依赖在文末单独说明，不以分发组件对待。

## 1. 字体（随仓库分发，OFL / GUST）

| 字体 | 用途 | 许可证 | 随附文件 |
|---|---|---|---|
| Noto Serif CJK SC（思源宋体 SC） | 题库正文、题干/解答编译（xelatex 排版原件） | SIL Open Font License 1.1 | `app/src/vendor/fonts/NotoSerifCJKsc-Regular.otf` + `OFL.txt`（OFL 1.1 全文） |
| Noto Sans CJK SC（思源黑体 SC） | 粗体/标题、统计图表文字 | SIL Open Font License 1.1 | `app/src/vendor/fonts/NotoSansCJKsc-Regular.otf` + `OFL.txt` |
| Droid Sans Fallback（Android 开源项目） | PDF 引擎（jsPDF）正文/标签/水印文本子集（TrueType 轮廓，引擎唯一支持的嵌入格式） | Apache License 2.0 | `app/src/vendor/fonts/DroidSansFallbackFull.ttf` + `APACHE-2.0.txt`（Apache 2.0 全文） |
| Latin Modern（LMRoman10-Regular / LMRoman12-Bold） | 公式与西文正文（TeX 运行时产出，内嵌子集随生成物分发） | GUST Font License | 见本文件第 6 节 GUST 声明；字库文件来自 TeX 发行版（外部运行时，不随仓库打包） |

说明：
- 发布物（`独立网页/*.html`、`题库检索.html`、`资料/字体.js`、原版 PDF）中内嵌的是上述字体的**子集**，
  经 fontTools 按需子集化生成（`app/src/generators/question_category/pdf_gen/print_assets.py`）。
- 历史名称：引擎内部曾使用 `STZhongsong`/`SimHei` 键名（对应 Windows 华文中宋/黑体，不可再分发）。
  公开发行版已全部改为 Noto（原件排版，键名 `NotoSerifCJKsc`/`NotoSansCJKsc`）与 Droid Sans Fallback（引擎文本子集，TrueType），Windows 商用字体不再进入任何发布物。

## 2. JavaScript 库（随仓库分发）

| 组件 | 版本/来源 | 许可证 | 随附文件 |
|---|---|---|---|
| jsPDF | 4.2.0（umd） | MIT（© 2010-2021 James Hall 等） | `app/pdf_engine/vendor/jspdf-LICENSE.txt` |
| pdf-lib | 1.17.x（min） | MIT（© 2019 Andrew Dillon） | `app/pdf_engine/vendor/pdf-lib-LICENSE.txt` |
| KaTeX | 0.16.x（min） | MIT（© Khan Academy 及其他贡献者） | `app/src/vendor/katex-LICENSE.txt` |
| pako | 1.0.x（inflate min） | MIT（© 2014-2017 by Vitaly Puzrin） | `项目资料/题库题目分类/PDF导出/vendor/pako-LICENSE.txt` |

## 3. Python 依赖（requirements.txt 声明，pip 安装，不随仓库捆绑）

| 包 | 许可证 | 备注 |
|---|---|---|
| numpy | BSD-3-Clause（含 0BSD/MIT/Zlib/CC0 组合声明，以发行版 LICENSE 为准） | |
| pandas | BSD-3-Clause | |
| scipy | BSD-3-Clause | 预编译 wheel 捆绑 OpenBLAS（BSD-3）/ LAPACK（BSD-3）/ GCC runtime（GPL-3.0 + GCC Runtime Library Exception 3.1）；义务随发行版 LICENSE 文件满足 |
| matplotlib | PSF 类宽松（Matplotlib License，以发行版 LICENSE/LICENSE_AMALGAMATED 为准） | |
| Pillow | MIT-CMU（PIL Software License） | |
| pypinyin | MIT | |
| openpyxl | MIT | |
| fontTools | MIT | 仅用于字体子集化（构建期） |

## 4. 外部运行时依赖（不随仓库分发）

- **TeX 发行版**（MiKTeX / TeX Live）：`xelatex`、`pdflatex`、`kpsewhich` 用于演示素材与公式位图的**构建期**生成。
  TeX 及其组件（含 Latin Modern 字库）按各自许可证（LPPL、GUST 等）由用户自行安装，不属于本仓库分发物。
  首次运行 `demo_data/demo_generate.py` 或离线管线前请先安装 MiKTeX/TeX Live 并确保上述命令可用。

## 5. 未分发的组件（明确说明）

- **PyMuPDF (fitz)**：AGPL-3.0 或 Artifex 商业双许可。本仓库**不捆绑、不依赖其运行**：
  - 不在 requirements.txt 默认清单中（注释说明）；
  - 无任何 PyMuPDF 二进制文件进入仓库；
  - 构建脚本（`demo_data/demo_generate.py`、`app/pdf_engine/offline_pages_v2.py`、
    `app/pdf_engine_data.py`、`app/src/generators/question_category/pdf_gen/print_assets.py`）
    中的 `import fitz` 均为**可选开发依赖**：仅当用户自行安装 PyMuPDF 并执行"从源重建 PNG/裁片"
    类开发任务时才需要；已发布的成品（HTML、PDF、PNG）不依赖它。
    用户自行安装 PyMuPDF 时应遵守其 AGPL-3.0/商业双许可条款。
- 旧清单中的 "plotlibs（vendored matplotlib）" 已不再随发行版分发（研究图表改为 PIL+numpy 自绘，
  matplotlib 按需 pip 安装），故从分发清单移除。

## 6. Latin Modern（GUST Font License）声明

Latin Modern 字体版权归 GUST e-foundry（Polish TeX Users Group）所有，按 GUST Font License 分发：
允许在"不受限的使用、修改、再分发（含商业用途）"前提下保留版权声明；
再分发时须随附许可证全文。本仓库内嵌的 Latin Modern 子集源自用户本机 TeX 发行版
（`kpsewhich lmroman10-regular / lmroman12-bold` 解析），TeX 发行版随附 GUST 许可证全文。

## 7. OFL 1.1 核心义务（Noto CJK）

- 字体可自由使用、修改、再分发（含商业用途）；
- 不得单独售卖字体本身；修改版须以 OFL 许可并以不同保留字体名分发；
- 再分发须保留版权声明与 OFL 全文（本仓库 `app/src/vendor/fonts/OFL.txt`）。
- Noto CJK 版权：© Google Inc.（2014–2024）与 Adobe 等贡献者。
