"""把逐题结果写成一份能直接读的中文报告。

两条刻意设计：
- **不打印企业原文**。默认只出现「要点名 + 是否命中」，原文短句要显式加 `--show-quotes`，
  并在报告头标注「含原文，勿公开」。
- **小样本不说大话**。结论句必须带样本数，且不写「显著」「证明」这类词。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from evals.compare import LABELS, STRATEGIES
from evals.evidence import fully_covered
from evals.models import Dataset, Item, ItemResult

KIND_LABEL = {"single_clause": "单条款", "cross_clause": "跨条款", "insufficient": "资料不足"}
STATUS_LABEL = {"ok": "完成", "failed": "失败", "incomparable": "不可比"}
REVIEW_LABEL = {"unreviewed": "待复核", "correct": "恰当说明不足", "wrong": "无依据结论"}


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


def _ms(value: int | None) -> str:
    return "—" if value is None else f"{value / 1000:.1f}s"


def _tally(results: list[ItemResult], strategy: str) -> tuple[int, int]:
    """(完整命中题数, 有效题数)。资料不足题与失败题都不进这个分子分母。"""
    eligible = [
        r for r in results
        if r.kind != "insufficient" and r.outcomes[strategy].status == "ok"
    ]
    full = sum(1 for r in eligible if fully_covered(r.hits.get(strategy, [])))
    return full, len(eligible)


def _headline(results: list[ItemResult]) -> str:
    rows = []
    for strategy in STRATEGIES:
        full, eligible = _tally(results, strategy)
        rows.append(f"{LABELS[strategy]} {full}/{eligible}")
    cross = [r for r in results if r.kind == "cross_clause"]
    cross_rows = []
    for strategy in STRATEGIES:
        full, eligible = _tally(cross, strategy)
        cross_rows.append((full, eligible, LABELS[strategy]))
    tail = ""
    if cross_rows[0][0] != cross_rows[1][0]:
        tail = (
            f"差别落在跨条款题：{cross_rows[0][2]} {cross_rows[0][0]}/{cross_rows[0][1]}，"
            f"{cross_rows[1][2]} {cross_rows[1][0]}/{cross_rows[1][1]}。"
        )
    return (
        f"可回答题里完整找齐依据的：{'，'.join(rows)}。{tail}"
        f"样本只有 {len(results)} 道，这些数字只说明这一批题的情况，不足以下总体结论。"
    )


def build(dataset: Dataset, results: list[ItemResult], meta: dict[str, str], show_quotes: bool = False) -> str:
    lines: list[str] = []
    title = "知序证据评测报告"
    if dataset.synthetic:
        title += "（合成示例）"
    lines += [f"# {title}", ""]
    lines += [f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}｜文档版本：{dataset.doc_snapshot or '未填'}"]
    if meta:
        lines += ["｜".join(f"{k}：{v}" for k, v in meta.items() if v)]
    lines += [""]

    if dataset.synthetic:
        lines += [
            "> 本报告使用合成示例数据。片段命中和耗时均由预设脚本生成，**不能当作企业实测结果**。",
            "",
        ]
    if show_quotes:
        lines += ["> 本报告包含文档原文短句，仅限本地核对，不要公开或提交到仓库。", ""]

    lines += ["## 结论", "", _headline(results), ""]

    lines += ["## 按题型汇总", "", "| 题型 | 题数 | 混合检索 完整命中/有效 | 多步检索 完整命中/有效 |", "|---|---:|---:|---:|"]
    for kind in ("single_clause", "cross_clause", "insufficient"):
        group = [r for r in results if r.kind == kind]
        if not group:
            continue
        cells = []
        for strategy in STRATEGIES:
            if kind == "insufficient":
                reviewed = [r for r in group if r.review.get(strategy) in ("correct", "wrong")]
                cells.append(f"已复核 {len(reviewed)}/{len(group)}")
            else:
                full, eligible = _tally(group, strategy)
                cells.append(f"{full}/{eligible}")
        lines.append(f"| {KIND_LABEL[kind]} | {len(group)} | {cells[0]} | {cells[1]} |")
    lines += [""]

    lines += ["## 逐题对照", ""]
    head = "| 题 | 问题 | 题型 | 必须依据 | 混合检索 | 多步检索 |"
    lines += [head, "|---|---|---|---:|---|---|"]
    for r in results:
        cells = []
        for strategy in STRATEGIES:
            outcome = r.outcomes[strategy]
            if outcome.status != "ok":
                cells.append(f"{STATUS_LABEL[outcome.status]}｜{outcome.error or '无原因'}")
                continue
            if r.kind == "insufficient":
                mark = REVIEW_LABEL.get(r.review.get(strategy, "unreviewed"), "待复核")
                cells.append(f"{mark}｜{_ms(outcome.elapsed_ms)}")
            else:
                hits = r.hits.get(strategy, [])
                got = sum(1 for h in hits if h.hit)
                cells.append(f"{got}/{len(hits)}｜{r.coverage(strategy):.0%}｜{_ms(outcome.elapsed_ms)}")
        need = str(r.required_count()) if r.kind != "insufficient" else "—"
        lines.append(f"| {r.item_id} | {r.question} | {KIND_LABEL[r.kind]} | {need} | {cells[0]} | {cells[1]} |")
    lines += [""]

    diffs = _diff_lines(results)
    lines += ["## 两种方法的差异", ""]
    lines += diffs if diffs else ["这一批题里，两种方法找齐的依据没有差别。"]
    lines += [""]

    failures = [
        f"- {r.item_id}（{LABELS[s]}）：{r.outcomes[s].error or '未说明'}"
        for r in results for s in STRATEGIES if r.outcomes[s].status != "ok"
    ]
    lines += ["## 失败与待复核", ""]
    lines += failures if failures else ["- 没有运行失败。"]
    pending = [
        f"- {r.item_id}（{LABELS[s]}）：资料不足题尚未人工复核"
        for r in results if r.kind == "insufficient"
        for s in STRATEGIES if r.review.get(s, "unreviewed") == "unreviewed"
    ]
    lines += pending
    lines += [""]

    if show_quotes:
        lines += _quote_lines(dataset, results)

    return "\n".join(lines).rstrip() + "\n"


def _diff_lines(results: list[ItemResult]) -> list[str]:
    out: list[str] = []
    for r in results:
        if r.kind == "insufficient" or any(r.outcomes[s].status != "ok" for s in STRATEGIES):
            continue
        cov = {s: r.coverage(s) for s in STRATEGIES}
        if cov["hybrid"] == cov["multihop"]:
            continue
        better = "hybrid" if (cov["hybrid"] or 0) > (cov["multihop"] or 0) else "multihop"
        worse = "multihop" if better == "hybrid" else "hybrid"
        out.append(
            f"- **{r.item_id}**：{LABELS[better]}找齐 {cov[better]:.0%}，"
            f"{LABELS[worse]}只有 {cov[worse]:.0%}，缺「{'、'.join(r.missing(worse)) or '无'}」"
        )
    return out


def _quote_lines(dataset: Dataset, results: list[ItemResult]) -> list[str]:
    by_id = {it.id: it for it in dataset.items}
    lines = ["## 附：标注原文（核对用）", ""]
    for r in results:
        item = by_id.get(r.item_id)
        if not item:
            continue
        lines.append(f"**{item.id}** {item.question}")
        for point in item.required_evidence:
            hits = r.hits.get("hybrid", []) + r.hits.get("multihop", [])
            matched = {h.matched for h in hits if h.matched}
            for ref in point.any_of:
                mark = "命中" if ref.chunk_id in matched else "未命中"
                lines.append(f"- [{mark}] {point.point}｜{ref.document}｜{ref.chunk_id}｜{ref.quote}")
        if item.absence:
            lines.append(f"- 资料不足：缺「{item.absence.fact}」，核对范围 {item.absence.scope}")
        lines.append("")
    return lines


def save(text: str, out_dir: Path, name: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / name
    path.write_text(text, encoding="utf-8")
    return path
