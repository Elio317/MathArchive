# 更新日志

本文件记录 MathArchive 发行候选版的可信变更（按时间倒序）。发行版构建时由 `release_builder` 自动追加条目。

## [0.1.0-demo] - 未发布（本地候选）

### 新增
- 公共 schema（`schema.sql` / `schema.py`）：五层事实库 31 表 + 5 视图，与正式工程结构对拍零差异。
- 演示数据：3 道原创示例题（题号 900001/900002/900003）+ 虚构学生/讲义/标签/使用记录。
- 发行配置：`release_profile.json` v2（白名单构建、空库播种、跳过在线采集）。
- 发布规则：`release_rules.json` v1（10 条规则：白名单/敏感扫描 10 类/内容哈希对照/许可证检查/门禁/原子切换/不可静默覆盖/可重复构建/离线优先）。
- 工程文档：README.md / README_EN.md / AGENTS.md / .gitignore / requirements.txt。

### 待决策（发布前）
- 许可证选择（由所有者最终确认）。
- `fitz`（PyMuPDF，AGPL 关注）与系统字体（不可再分发）的替换方案。
