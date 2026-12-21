"""成对跑同一批题：每道题固定跑同样的策略，失败单独记，不污染覆盖率。"""

from __future__ import annotations

from typing import Callable, Protocol

from evals.evidence import score_points
from evals.models import Dataset, Item, ItemResult, RunOutcome

STRATEGIES: tuple[str, str] = ("hybrid", "multihop")
LABELS = {"hybrid": "混合检索", "multihop": "多步检索"}


class AskProto(Protocol):
    def ask(self, question: str, strategy: str, **params: object) -> RunOutcome: ...


def run_item(client: AskProto, item: Item, strategies: tuple[str, ...] = STRATEGIES, **params: object) -> ItemResult:
    outcomes: dict[str, RunOutcome] = {}
    for strategy in strategies:
        try:
            outcome = client.ask(item.question, strategy=strategy, **params)
        except Exception as exc:  # 客户端异常不该让整批中断
            outcome = RunOutcome(strategy=strategy, status="failed", error=f"{type(exc).__name__}: {exc}")
        if outcome.status == "ok" and outcome.elapsed_ms is None:
            outcome = outcome.model_copy(update={"error": "缺少耗时，无法比较等待成本"})
        outcomes[strategy] = outcome

    hits = {
        strategy: score_points(item, outcome.sources)
        for strategy, outcome in outcomes.items()
        if outcome.status == "ok"
    }
    return ItemResult(
        item_id=item.id,
        kind=item.kind,
        question=item.question,
        outcomes=outcomes,
        hits=hits,
    )


def run_all(
    client: AskProto,
    dataset: Dataset,
    on_progress: Callable[[ItemResult], None] | None = None,
    **params: object,
) -> list[ItemResult]:
    results: list[ItemResult] = []
    for item in dataset.items:
        result = run_item(client, item, **params)
        results.append(result)
        if on_progress:
            on_progress(result)
    return results
