"""标注、运行结果与逐题记录的数据结构。

一条原则：标注只写「回答这个问题必须依据哪几条事实」，不写「答案该长成什么样」。
答案对不对由人工复核单独记录，绝不混进证据覆盖率——否则「找到了依据但把数字写反」
会被算成检索失败，改错方向。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Kind = Literal["single_clause", "cross_clause", "insufficient"]
Status = Literal["ok", "failed", "incomparable"]
Review = Literal["unreviewed", "correct", "wrong"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceRef(_Strict):
    """一个可作为依据的片段。`quote` 只用于人工核对，报告默认不打印。"""

    document: str
    chunk_id: str
    quote: str = ""


class RequiredPoint(_Strict):
    """回答必须落到的一条事实。`any_of` 是等价片段组：命中任意一个即算这一条命中。"""

    point: str
    any_of: list[EvidenceRef] = Field(min_length=1)


class Absence(_Strict):
    """资料不足题缺什么，以及在哪个可见范围内核对过。"""

    fact: str
    scope: str


class Item(_Strict):
    id: str
    kind: Kind
    question: str
    reference_points: list[str] = Field(default_factory=list)
    required_evidence: list[RequiredPoint] = Field(default_factory=list)
    absence: Absence | None = None
    notes: str = ""

    @model_validator(mode="after")
    def _shape(self) -> "Item":
        if self.kind == "insufficient":
            if self.absence is None:
                raise ValueError(f"{self.id}: 资料不足题必须写 absence（缺什么事实、核对过哪些可见文档）")
            if self.required_evidence:
                raise ValueError(f"{self.id}: 资料不足题不应有 required_evidence，否则覆盖率口径会互相冲突")
        else:
            if not self.required_evidence:
                raise ValueError(f"{self.id}: 可回答题必须至少有一条 required_evidence")
            if not self.reference_points:
                raise ValueError(f"{self.id}: 可回答题必须写 reference_points（参考答案要点）")
        names = [p.point for p in self.required_evidence]
        if len(names) != len({n.strip() for n in names}):
            raise ValueError(f"{self.id}: 同一个 point 不要出现两次，重复条款只算一次")
        return self


class Dataset(_Strict):
    name: str = "知序证据评测"
    doc_snapshot: str = ""
    synthetic: bool = False
    items: list[Item]

    @model_validator(mode="after")
    def _unique(self) -> "Dataset":
        ids = [it.id for it in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("题目 id 有重复")
        return self


class Source(_Strict):
    """知序 `sources` 事件里的一个引用片段。"""

    chunk_id: str
    document: str = ""
    title: str = ""


class RunOutcome(_Strict):
    """一次提问的结果。`failed` 与「答得不好」是两件事，必须分开记。"""

    strategy: str
    status: Status = "ok"
    answer: str = ""
    sources: list[Source] = Field(default_factory=list)
    elapsed_ms: int | None = None
    error: str = ""
    trace: list[str] = Field(default_factory=list)


class PointHit(_Strict):
    point: str
    hit: bool
    matched: str | None = None


class ItemResult(_Strict):
    item_id: str
    kind: Kind
    question: str
    outcomes: dict[str, RunOutcome]
    hits: dict[str, list[PointHit]] = Field(default_factory=dict)
    review: dict[str, Review] = Field(default_factory=dict)
    note: str = ""

    def coverage(self, strategy: str) -> float | None:
        """该策略的证据覆盖率。资料不足题不参与，返回 None。"""
        hits = self.hits.get(strategy)
        if self.kind == "insufficient" or not hits:
            return None
        return sum(1 for h in hits if h.hit) / len(hits)

    def required_count(self) -> int:
        return len(self.hits.get("hybrid") or self.hits.get("multihop") or [])

    def missing(self, strategy: str) -> list[str]:
        return [h.point for h in self.hits.get(strategy, []) if not h.hit]
