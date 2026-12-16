-- MathArchive 公共数据库内核 · 结构定义（MA-002A）
-- 来源：项目正式生成程序 db_build.py（CREATE TABLE/INDEX/VIEW 静态提取，只读提取未执行原脚本）
--       + db_classify.py 的 material_class（并入 db_classify_v02.py 的 has_ans_tex 列）。
-- 约定：本文件只含结构，不含任何数据、路径、学校名称；所有语句保持与正式库语义一致。
-- 版本：见 schema.py 的 SCHEMA_VERSION。

CREATE TABLE raw_registry(path TEXT PRIMARY KEY, kind TEXT, size INTEGER, sha256 TEXT, source_dir TEXT, captured_at TEXT, note TEXT);
CREATE TABLE raw_qbank(qid TEXT, source TEXT, orig_no TEXT, prefix TEXT, content TEXT, origin_text TEXT, row_no INTEGER, reg_path TEXT);
CREATE TABLE raw_lecture(qid TEXT, lecture_id TEXT, category TEXT, name TEXT, block TEXT, pos TEXT, row_no INTEGER);
CREATE TABLE raw_tag_level(level TEXT, tag TEXT, cnt INTEGER, qid_range TEXT, row_no INTEGER);
CREATE TABLE raw_tag_flat(tag TEXT, cnt INTEGER, qid_range TEXT, segs INTEGER, row_no INTEGER);
CREATE TABLE raw_source_range(source TEXT, cnt INTEGER, qid_range TEXT, segs INTEGER, note TEXT, row_no INTEGER);
CREATE TABLE raw_usage(qid TEXT, cohort TEXT, class_no TEXT, reg_path TEXT);
CREATE TABLE raw_student(sid TEXT, name TEXT, cohort TEXT, c1 TEXT, c2 TEXT, c3 TEXT, reg_path TEXT, row_no INTEGER);
CREATE TABLE raw_admission(admission_id INTEGER PRIMARY KEY, class_no TEXT, name TEXT, group_name TEXT, college_cat TEXT, major TEXT, score TEXT, note TEXT, row_no INTEGER, reg_path TEXT);
CREATE TABLE raw_luqu(row_no INTEGER PRIMARY KEY, name TEXT, dest TEXT, reg_path TEXT);
CREATE TABLE raw_olddiff(qid TEXT, first_diff INTEGER, cur_digest TEXT, archived TEXT, arch_file TEXT, row_no INTEGER);
CREATE TABLE question(qid TEXT PRIMARY KEY, source TEXT, orig_no TEXT, prefix TEXT, content TEXT, origin_text TEXT, raw_row INTEGER);
CREATE TABLE question_version(qid TEXT, version_no INTEGER, kind TEXT, text_digest TEXT, asset_id TEXT, note TEXT, PRIMARY KEY(qid, version_no));
CREATE TABLE lecture(lecture_id TEXT PRIMARY KEY, name TEXT);
CREATE TABLE lecture_item(lecture_id TEXT, qid TEXT, category TEXT, block TEXT, pos TEXT, row_no INTEGER, PRIMARY KEY(lecture_id, qid, pos));
CREATE TABLE tag(tag TEXT PRIMARY KEY, level TEXT, cnt INTEGER);
CREATE TABLE question_tag(qid TEXT, tag TEXT, PRIMARY KEY(qid, tag));
CREATE TABLE student(sid TEXT PRIMARY KEY, name TEXT, cohort TEXT);
CREATE TABLE student_class(sid TEXT, stage TEXT, class_no TEXT, PRIMARY KEY(sid, stage, class_no));
CREATE TABLE usage_record(qid TEXT, cohort TEXT, class_no TEXT, reg_path TEXT);
CREATE TABLE admission(admission_id INTEGER PRIMARY KEY, class_no TEXT, name TEXT, group_name TEXT, college_cat TEXT, major TEXT, score TEXT, note TEXT, sid TEXT);
CREATE TABLE asset(asset_id TEXT PRIMARY KEY, kind TEXT, qid TEXT, rel_path TEXT, page INTEGER, height REAL, source_file TEXT);
CREATE TABLE text_source(qid TEXT, kind TEXT, text TEXT, PRIMARY KEY(qid, kind));
CREATE TABLE pub_artifact(rel_path TEXT PRIMARY KEY, kind TEXT, size INTEGER, sha256 TEXT, built_at TEXT);
CREATE TABLE student_record(qid TEXT, exam_date TEXT, sid TEXT, name TEXT, scores TEXT, scores_norm TEXT, cls TEXT, is_loss INTEGER, score_count INTEGER, PRIMARY KEY(qid, exam_date, sid, cls, scores_norm));
CREATE TABLE goal_unit(unit TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE goal(code TEXT PRIMARY KEY, unit TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL, description_archive TEXT NOT NULL, is_current INTEGER NOT NULL, declared_count INTEGER NOT NULL, source TEXT NOT NULL);
CREATE TABLE question_goal(qid TEXT NOT NULL, code TEXT NOT NULL, unit TEXT NOT NULL, valid INTEGER NOT NULL, orphan_reason TEXT NOT NULL DEFAULT '', source TEXT NOT NULL, row_no INTEGER NOT NULL, PRIMARY KEY(qid, code));
CREATE TABLE lecture_goal(lecture_id TEXT NOT NULL, code TEXT NOT NULL, valid INTEGER NOT NULL, orphan_reason TEXT NOT NULL DEFAULT '', source TEXT NOT NULL, PRIMARY KEY(lecture_id, code, source));
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE version_manifest(name TEXT PRIMARY KEY, kind TEXT NOT NULL, path TEXT NOT NULL, size INTEGER, mtime REAL, sha256 TEXT, built_at TEXT NOT NULL);
CREATE TABLE material_class(qid TEXT PRIMARY KEY, cls TEXT, has_tex INTEGER, has_stem INTEGER, has_crop INTEGER, has_ans INTEGER, has_png INTEGER, has_old INTEGER, is_olddiff INTEGER, has_ans_tex INTEGER DEFAULT 0);
CREATE INDEX ix_qb_qid ON raw_qbank(qid);
CREATE INDEX ix_ur_qid ON usage_record(qid);
CREATE INDEX ix_qt_tag ON question_tag(tag);
CREATE INDEX ix_as_qid ON asset(qid);
CREATE INDEX ix_ts_qid ON text_source(qid);
CREATE INDEX ix_li_qid ON lecture_item(qid);
CREATE INDEX ix_sr_sid ON student_record(sid);
CREATE INDEX ix_sr_qid ON student_record(qid);
CREATE INDEX ix_qg_code ON question_goal(code);
CREATE VIEW v_usage_count AS SELECT qid, COUNT(DISTINCT class_no) AS classes, COUNT(*) AS records FROM usage_record GROUP BY qid;
CREATE VIEW v_tag_count AS SELECT t.tag, t.level, t.cnt AS declared, COUNT(DISTINCT qt.qid) AS actual FROM tag t LEFT JOIN question_tag qt ON qt.tag = t.tag GROUP BY t.tag;
CREATE VIEW v_qid_loss AS SELECT qid, COUNT(*) AS records, SUM(is_loss) AS loss_records FROM student_record GROUP BY qid;
CREATE VIEW v_student_loss AS SELECT sid, COUNT(*) AS records, SUM(is_loss) AS loss_records FROM student_record GROUP BY sid;
CREATE VIEW v_goal_gap AS SELECT q.qid FROM question q WHERE NOT EXISTS(SELECT 1 FROM question_goal g JOIN goal gg ON gg.code = g.code WHERE g.qid = q.qid AND g.valid = 1 AND gg.is_current = 1);
