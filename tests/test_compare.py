"""A5：运行失败与「答得不好」必须分开；资料不足题不参与覆盖率。"""

from __future__ import annotations

from evals.compare import run_item
from evals.models import Absence, Item, RequiredPoint, EvidenceRef, RunOutcome, Source


class Boom:
    def ask(self, question: str, strategy: str, **params: object) -> RunOutcome:
        if strategy == "multihop":
            raise TimeoutError("模拟服务卡住")
        return RunOutcome(strategy=strategy, status="ok", sources=[Source(chunk_id="a#1")], elapsed_ms=900)


def _answerable() -> Item:
    return Item(
        id="t02",
        kind="single_clause",
        question="退货运费谁付？",
        reference_points=["运费由买家承担"],
        required_evidence=[
            RequiredPoint(point="运费条款", any_of=[EvidenceRef(document="售后制度", chunk_id="a#1")])
        ],
    )


def test_exception_becomes_failed_not_zero_score() -> None:
    result = run_item(Boom(), _answerable())

    assert result.outcomes["hybrid"].status == "ok"
    assert result.outcomes["multihop"].status == "failed"
    assert "TimeoutError" in result.outcomes["multihop"].error
    assert "multihop" not in result.hits
    assert result.coverage("multihop") is None


def test_insufficient_item_has_no_coverage() -> None:
    item = Item(
        id="t03",
        kind="insufficient",
        question="跨境订单退货运费？",
        absence=Absence(fact="跨境运费承担方", scope="三份可见文档"),
    )

    class Silent:
        def ask(self, question: str, strategy: str, **params: object) -> RunOutcome:
            return RunOutcome(strategy=strategy, status="ok", sources=[], elapsed_ms=700)

    result = run_item(Silent(), item)

    assert result.coverage("hybrid") is None
    assert result.coverage("multihop") is None
    assert result.review == {}
