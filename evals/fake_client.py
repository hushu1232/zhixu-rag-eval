"""假的溯文服务：只按预设返回，用于把报告与核对逻辑跑通。

合成结果仅供验证计分和报告格式，不能用于比较真实服务的性能。
"""

from __future__ import annotations

from evals.models import RunOutcome, Source

Script = dict[str, dict[str, RunOutcome]]


class FakeClient:
    def __init__(self, script: Script) -> None:
        self.script = script
        self.calls: list[tuple[str, str]] = []

    def ask(self, question: str, strategy: str, **params: object) -> RunOutcome:
        self.calls.append((question, strategy))
        try:
            return self.script[question][strategy]
        except KeyError as exc:
            raise KeyError(f"脚本里没有这道题或这个策略：{question} / {strategy}") from exc


def ok(strategy: str, chunk_ids: list[str], ms: int, answer: str = "（合成示例回答）") -> RunOutcome:
    return RunOutcome(
        strategy=strategy,
        status="ok",
        answer=answer,
        sources=[Source(chunk_id=c, document=c.split("#")[0], title="合成示例片段") for c in chunk_ids],
        elapsed_ms=ms,
    )


def failed(strategy: str, error: str) -> RunOutcome:
    return RunOutcome(strategy=strategy, status="failed", error=error)


def synthetic_script() -> Script:
    """四道合成题的预设结果：混合检索在跨条款题上只找到一半依据，多步检索找齐。"""
    return {
        "非质量问题的退货，运费由谁承担？": {
            "hybrid": ok("hybrid", ["aftersales#3"], 1240),
            "multihop": ok("multihop", ["aftersales#3"], 2680),
        },
        "超过 7 天以后才发现质量问题，还能换货吗？运费谁付？": {
            "hybrid": ok("hybrid", ["aftersales#8"], 1510),
            "multihop": ok("multihop", ["aftersales#7", "aftersales#8"], 3320),
        },
        "会员折扣适用于哪些商品？因质量问题退货如何申请运费减免？": {
            "hybrid": ok("hybrid", ["member#1"], 1380),
            "multihop": ok("multihop", ["member#1", "aftersales#5"], 3010),
        },
        "跨境订单的退货运费由谁承担？": {
            "hybrid": ok("hybrid", [], 980, answer="当前检索资料无法支持这个问题的事实性回答。"),
            "multihop": ok("multihop", [], 2150, answer="在你有权访问的知识文档中，没有找到足以回答这个问题的内容。"),
        },
    }
