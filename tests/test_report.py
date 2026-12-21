"""A4 与报告边界：答案错了不改写覆盖率；默认不带原文；合成示例必须自带警告。"""

from __future__ import annotations

from pathlib import Path

from evals import dataset as ds_mod
from evals import report
from evals.compare import run_all
from evals.fake_client import FakeClient, synthetic_script

DATASET = Path("examples/dataset.synthetic.json")


def _results():
    ds = ds_mod.load(DATASET)
    return ds, run_all(FakeClient(synthetic_script()), ds)


def test_a4_wrong_answer_keeps_evidence_coverage() -> None:
    ds, results = _results()
    target = next(r for r in results if r.item_id == "d02")
    target.review = {"hybrid": "wrong", "multihop": "correct"}

    text = report.build(ds, results, {"服务": "合成示例"})

    assert "50%" in text
    assert "100%" in text


def test_synthetic_report_is_labeled_and_contains_no_quotes_by_default() -> None:
    ds, results = _results()
    text = report.build(ds, results, {"服务": "合成示例"})

    assert "合成示例" in text
    assert "不能当作企业实测结果" in text
    assert "不受 7 天受理期限限制" not in text


def test_show_quotes_switches_warning_and_appendix() -> None:
    ds, results = _results()
    text = report.build(ds, results, {"服务": "合成示例"}, show_quotes=True)

    assert "不要公开" in text
    assert "标注原文（核对用）" in text
    assert "不受 7 天受理期限限制" in text


def test_diff_section_names_the_missing_point() -> None:
    ds, results = _results()
    text = report.build(ds, results, {"服务": "合成示例"})

    assert "质量例外条款" in text
    assert "多步检索找齐 100%" in text
