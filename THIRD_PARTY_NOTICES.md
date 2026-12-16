# Third-Party Notices（第三方组件声明）

本发行包随分发以下第三方组件，均按各自许可证条款使用。完整清单与许可证说明见 `THIRD_PARTY_LICENSES.md`。

## 1. jsPDF 4.2.0 — MIT License
- 文件：`app/pdf_engine/vendor/jspdf-4.2.0.umd.min.js`、`app/pdf_engine/vendor/jspdf-LICENSE.txt`
- 项目：https://github.com/parallax/jsPDF
- 版权：Copyright (c) 2010-2024 James Hall, https://github.com/parallax/jsPDF and contributors
- 用途：PDF 导出引擎底层排版输出。

## 2. pdf-lib — MIT License
- 文件：`app/pdf_engine/vendor/pdf-lib.min.js`、`app/pdf_engine/vendor/pdf-lib-LICENSE.txt`
- 项目：https://github.com/Hopding/pdf-lib
- 版权：Copyright (c) 2019 Andrew Dillon
- 用途：PDF 页面组装与字体嵌入。

## 3. KaTeX — MIT License
- 文件：`app/src/vendor/katex.min.js`、`app/src/generators/question_category/pdf_gen/vendor/katex.min.js`（附 `katex-LICENSE.txt`）
- 项目：https://github.com/KaTeX/KaTeX
- 版权：Copyright (c) 2013-2020 Khan Academy and other contributors
- 用途：数学公式网页端渲染。

## 4. pako — MIT License
- 文件：`项目资料/题库题目分类/PDF导出/vendor/pako_inflate.min.js`（附 `pako-LICENSE.txt`）
- 项目：https://github.com/nodeca/pako
- 版权：Copyright (C) 2014-2017 by Vitaly Puzrin and Andrei Tuputcyn
- 用途：离线页面压缩数据解压。

## 5. Noto Serif CJK SC / Noto Sans CJK SC — SIL Open Font License 1.1
- 文件：`app/src/vendor/fonts/NotoSerifCJKsc-Regular.otf`、`app/src/vendor/fonts/NotoSansCJKsc-Regular.otf`（附 `OFL.txt`）
- 项目：https://github.com/notofonts/noto-cjk
- 版权：© Google Inc.（2014–2024）与 Adobe 等贡献者
- 用途：题库正文、题干/解答编译、PDF 引擎正文与统计图表文字（发布物中为子集化内嵌）。

## 6. Latin Modern（LMRoman10-Regular / LMRoman12-Bold）— GUST Font License
- 来源：用户本机 TeX 发行版（外部运行时），内嵌子集随生成物分发
- 版权：GUST e-foundry（Polish TeX Users Group）
- 用途：公式与西文正文排版字体。

## 构建期工具（不随发行包分发，仅构建/研究阶段使用）
- TeX 发行版（MiKTeX/TeX Live：xelatex、pdflatex、kpsewhich）——按各自许可证由用户安装。
- Python 开发依赖：PyMuPDF（fitz，AGPL-3.0/商业双许可，仅可选开发用途，本仓库不捆绑）；fontTools（MIT，字体子集化）。
- 其余 Python 运行依赖（numpy/pandas/scipy/matplotlib/Pillow/pypinyin/openpyxl）由 requirements.txt 声明，pip 安装，见 `THIRD_PARTY_LICENSES.md`。

本发行包中所有示例数据均为虚构演示数据，不包含任何真实学生个人信息。
