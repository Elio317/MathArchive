"""从数据库取出一份讲义的全部条目，按离线导出采用的板块及项次排列后分页。"""
import re

BLOCK_ORDER = ('课时目标', '双基梳理', '课前回顾', '知识体验', '课前练习', '课堂例题', '课堂练习题目', '巩固新知', '随堂练习卷试题', '课后作业', '课后练习', '课后巩固', '习题', '练习题', 'A组', 'B组', '基础题', '中等题', '解答题', '题目', '填空题', '选择题', '暑假作业题目', '寒假作业', '寒假作业题目', '周末卷试题', '周末卷题目', '赋能练习题', '基础小练习题目', '补充作业题', '统考复习题', '统考复习卷题目', '复习卷题目', '校本作业', '备选题目')
BLOCK_INDEX = {block:index for index,block in enumerate(BLOCK_ORDER)}

def ordered(connection, lecture):
    rows = connection.execute(
        "select qid,category,block,pos from lecture_item where lecture_id=? order by row_no",
        (lecture,)
    )
    entries = []
    first = {}
    for row in rows:
        block = row[2]
        match = re.search(r"\d+",row[3] or "")
        position = int(match.group()) if match else 10**9
        first[block] = min(position,first.get(block,9999))
        entries.append((row,position))
    def sort_key(item):
        row,position = item
        block = row[2]
        homework = lecture.startswith("G") and block in ("课后作业","题目")
        return (homework,first[block],BLOCK_INDEX.get(block,len(BLOCK_ORDER)),block,position)
    return [row for row,position in sorted(entries,key=sort_key)]
