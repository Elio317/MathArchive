"""研究报告（HTML）构建：免责声明 + 配置声明 + 指标定义 + 各统计章节。

报告与图表/导出文件同样保留免责声明原文；内容不嵌入版本目录名/时间戳，
保证同种子同配置重算的产物字节一致。
"""
from __future__ import annotations

import html

from research_common import (DISCLAIMER, INDICATOR_DEFS, REGRESSION_NOTE, CLUSTER_WARNING,
                             fmt, json_dumps, load_config)


def _esc(s) -> str:
    return html.escape(str(s), quote=True)


def _tbl(rows: list[list], head: list[str]) -> str:
    h = "".join(f"<th>{_esc(c)}</th>" for c in head)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc('' if v is None else v)}</td>" for v in r) + "</tr>"
        for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>"


def _kv(d: dict) -> str:
    return "".join(f"<li><b>{_esc(k)}</b>：{_esc(v)}</li>" for k, v in d.items())


def build_report(results: dict, cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    m = results["指标汇总"]
    fit = results["残差模型"]
    reg = results["回归"]
    fe = results.get("固定效应回归")
    clu = results.get("聚类稳健")
    adv = results["高级统计"]
    bs = results["bootstrap"]
    sens = results["权重敏感性"]
    perm = results["班级置换"]
    mat = results["矩阵"]
    excluded = results["被排除"]

    sections = []
    sections.append(
        f"<h2>一、免责声明与数据说明</h2>"
        f"<p class='disclaimer'>{_esc(DISCLAIMER)}</p>"
        f"<p>本报告为公开版演示配置，不声称与原学校研究一致。研究数据全部为独立生成的模拟数据，"
        f"存放于 app/研究数据/，与题库演示数据完全隔离。</p>")
    sections.append(
        f"<h2>二、研究指标定义</h2><ul>"
        + "".join(f"<li>{_esc(name)}＝{_esc(desc)}</li>" for name, desc in INDICATOR_DEFS)
        + "</ul>")
    sections.append(
        f"<h2>三、数据规模与样本门槛</h2><ul>"
        f"<li>模拟对象数：{results['生成规模']['对象数']}</li>"
        f"<li>考试批次：{results['生成规模']['考试批次数']}；作业批次：{results['生成规模']['作业批次数']}</li>"
        f"<li>日期级记录：{results['生成规模']['日期级记录数']}</li>"
        f"<li>考试应答小题：{results['生成规模']['考试应答小题数']}；作业应答小题：{results['生成规模']['作业应答小题数']}"
        f"（实交 {results['生成规模']['作业实交小题数']}，缺交 {results['生成规模']['作业缺交小题数']}）</li>"
        f"<li>有效样本数：{fit['有效样本数']}（总 {m['对象数']}，排除 {len(excluded)}）</li>"
        f"<li>有效样本筛选条件：剔除作业全缺交（没有任何已记录作业小题）的对象后纳入分析；"
        f"被剔除对象单独列示如下。</li>"
        f"</ul>"
        f"<h3>被排除对象</h3>"
        + _tbl([[d['学生id'], d['模拟班级'], d['排除原因']] for d in excluded],
               ["学生id", "模拟班级", "排除原因"]))
    sections.append(
        f"<h2>四、指标描述</h2>"
        f"<p>E 均值={m['E均值']}，标准差={m['E标准差']}；N 均值={m['N均值']}，标准差={m['N标准差']}；"
        f"提交率均值={m['提交率均值']}，失分率均值={m['失分率均值']}，缺交率均值={m['缺交率均值']}（均基于有效样本）。</p>")
    sections.append(
        f"<h2>五、残差模型</h2>"
        f"<p>预测考试正确率 E ~ {' + '.join(fit['预测变量'])}（线性模型）。"
        f"残差 = 预测考试正确率 − 实际考试正确率；"
        f"残差百分位 = 残差在有效研究样本中的相对位置，并列排名方法：{fit['并列排名方法']}。</p>"
        f"<ul><li>系数：{', '.join(f'{c}' for c in fit['系数'])}</li>"
        f"<li>残差均方根（RMSE）：{fmt(fit['残差均方根'])}</li>"
        f"<li>有效样本数：{fit['有效样本数']}</li></ul>")
    sections.append(
        f"<h2>六、回归（OLS + HC3 稳健标准误）</h2>"
        f"<p class='note'>{_esc(reg['说明'])}</p>"
        f"<p>方法与口径：因变量 E 与各比例型自变量均为 0–1 比例（原始单位，未做标准化）；"
        f"系数表示自变量变动 1 个单位（100 个百分点）对应的 E 变动，故另列「每 +10pp 关联」"
        f"（系数 × 0.10）便于解读；标准误为 HC3 异方差稳健；有效样本 {reg['n']} 名"
        f"（筛选条件见第三节）；班级固定效应以虚拟变量实现（去除首类后纳入）；"
        f"聚类稳健标准误仅作独立参考，不作为主要结论。所有系数均为关联估计，不是因果效应。</p>"
        + _tbl([[r['项'], r['系数'], r['HC3标准误'], r['t值'], r['p值'],
                 r['置信下限'], r['置信上限'], r['每10pp关联']]
                for r in reg['行']],
               ["项", "系数", "HC3 标准误", "t 值", "p 值", "CI 下限", "CI 上限", "每 +10pp 关联"])
        + f"<p>n={reg['n']}，k={reg['k']}，df={reg['df']}；"
          f"整体 F={reg['F统计量']}，p={reg['F检验p值']}。</p>")
    if fe:
        sections.append(
            f"<h2>七、班级固定效应（追加班级虚拟变量）</h2>"
            + _tbl([[r['项'], r['系数'], r['HC3标准误'], r['p值']] for r in fe['行']],
                   ["项", "系数", "HC3 标准误", "p 值"]))
    if clu:
        sections.append(
            f"<h2>八、聚类稳健标准误（独立函数保留）</h2>"
            f"<p>聚类变量：{_esc(clu['聚类变量'])}；聚类数：{clu['聚类数']}。"
            f"{_esc(clu['警示'] or '')} {'（此结果不作为主要结论）' if not clu['primary'] else ''}</p>"
            + _tbl([[r['项'], r['系数'], r['HC3标准误'], r['p值']] for r in clu['表']['行']],
                   ["项", "系数", "聚类稳健标准误", "p 值"]))
    a = adv
    sections.append(
        f"<h2>九、高级统计</h2>"
        f"<p>{_esc(a['说明'])}</p><ul>"
        f"<li>Pearson 一致性：r={a['pearson']['r']}，p={a['pearson']['p值']}，"
        f"95% CI=[{a['pearson']['置信区间'][0]}, {a['pearson']['置信区间'][1]}]</li>"
        f"<li>Spearman 秩相关：ρ={a['spearman']['rho']}，p={a['spearman']['p值']}</li>"
        f"<li>偏 Spearman（控制提交率、失分率）：ρ={a['partial_spearman']['rho']}，"
        f"p={a['partial_spearman']['p值']}，{a['partial_spearman']['自由度修正']}</li>"
        f"<li>配对 t（E−N）：t={a['paired_t']['t值']}，p={a['paired_t']['p值']}，"
        f"差值均值={a['paired_t']['差值均值']}</li>"
        f"<li>Wilcoxon：统计量={a['wilcoxon']['统计量']}，p={a['wilcoxon']['p值']}，"
        f"非零差值数={a['wilcoxon']['非零差值数']}（{a['wilcoxon']['说明']}）</li>"
        f"<li>BH-FDR（α=0.05）：检验总数 {a['bh_fdr']['检验总数']}，显著数 {a['bh_fdr']['显著数']}；"
        f"{', '.join(f'{k}：{v}' for k, v in a['bh_fdr']['判定'].items())}</li>"
        f"</ul>")
    sections.append(
        f"<h2>十、日期级 Bootstrap</h2>"
        f"<p>总次数={bs['总次数']}，有效次数={bs['有效次数']}，无效次数={bs['无效次数']}；"
        f"分层键：{', '.join(bs['分层键'])}；重采样单位：{bs['重采样单位']}。{_esc(bs['说明'])}</p>"
        f"<h3>有效重采样中 Top{bs['TopK']} 频率</h3>"
        + _tbl([[r['学生id'], r['频次'], r['频率']] for r in bs['有效重采样Top频率']],
               ["学生id", "频次", "频率"])
        + f"<h3>全部重采样中 Top{bs['TopK']} 频率</h3>"
        + _tbl([[r['学生id'], r['频次'], r['频率']] for r in bs['全部重采样Top频率']],
               ["学生id", "频次", "频率"]))
    sections.append(
        f"<h2>十一、考试权重敏感性</h2>"
        f"<p>{_esc(sens['说明'])} 基准 E 均值={sens['基准E均值']}。</p>"
        + _tbl([[r['权重系数'], r['作用对象'], r['E均值'], r['残差百分位Spearman相关'], r['Top20重合数']]
                for r in sens['行']],
               ["权重系数", "作用对象", "E 均值", "残差百分位 Spearman 相关", "Top20 重合数"]))
    sections.append(
        f"<h2>十二、班级置换检验</h2>"
        f"<p>观察 F={perm['观察F统计量']}，置换 p={perm['置换p值']}，"
        f"置换次数={perm['置换次数']}（种子 {perm['种子']}）。{_esc(perm['置换假设'])}</p>"
        f"<ul>" + "".join(f"<li>{_esc(k)}：{_esc(v)}</li>" for k, v in perm['班级均值'].items()) + "</ul>")
    sections.append(
        f"<h2>十三、二维矩阵</h2>"
        f"<p>点={mat['点数']}（有效样本），5×5 分箱总数={mat['分箱总数']}；"
        f"横轴=残差百分位，纵轴=作业提交率（%）（纵轴范围按实际指标范围 "
        f"[{mat['y范围'][0]}, {mat['y范围'][1]}]）。</p>"
        f"<p>椭圆标注为「近似均值置信区域」（不宣称 95% 个体保证）；"
        f"KDE 等值线仅表示模拟数据密度高低，不是预测个人升学结果的确定性分类边界。</p>"
        + "".join(f"<p>KDE 跳过：{_esc(s['分组'])} —— {_esc(s['原因'])}</p>" for s in mat['kde跳过'])
        + f"<p>交互矩阵见「二维矩阵交互.html」。</p>")
    sections.append(
        f"<h2>十四、限制声明</h2>"
        f"<p>{_esc(REGRESSION_NOTE)} 全部数字仅用于展示统计方法流程，"
        f"不代表任何真实教育群体，也不能据此判定个人作弊或推断因果关系。</p>")

    body = "\n".join(sections)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>研究报告 · 统计研究中心（公开演示版）</title>
<style>
  body {{ font-family: "Microsoft YaHei", sans-serif; max-width: 980px; margin: 24px auto; color: #222; }}
  h1 {{ font-size: 22px; }}
  h2 {{ font-size: 17px; border-bottom: 1px solid #ddd; padding-bottom: 4px; margin-top: 26px; }}
  h3 {{ font-size: 14px; }}
  table {{ border-collapse: collapse; margin: 8px 0; font-size: 13px; }}
  th, td {{ border: 1px solid #ccc; padding: 4px 8px; text-align: right; }}
  th:first-child, td:first-child {{ text-align: left; }}
  .disclaimer {{ background: #fff7e6; border: 1px solid #ffd591; padding: 10px 14px; }}
  .note {{ color: #666; font-size: 13px; }}
  ul {{ font-size: 13px; }}
</style>
</head>
<body>
<h1>研究报告 · 统计研究中心（公开演示版）</h1>
{body}
</body>
</html>
"""
