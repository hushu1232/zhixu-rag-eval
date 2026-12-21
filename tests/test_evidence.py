"""A2 / A3：一条依据只算一次，等价片段命中任一即可。"""

from __future__ import annotations

from evals.evidence import coverage, fully_covered, score_points
from evals.models import EvidenceRef, Item, RequiredPoint, Source


def _item() -> Item:
    return Item(
        id="t01",
        kind="cross_clause",
        question="超过期限的质量问题还能换货吗？运费谁付？",
        reference_points=["质量例外", "运费承担"],
        required_evidence=[
            RequiredPoint(
                point="质量例外条款",
                any_of=[
                    EvidenceRef(document="售后制度", chunk_id="after#7", quote="不受 7 天限制"),
                    EvidenceRef(document="质量办法", chunk_id="quality#2", quote="不受受理期限限制"),
                ],
            ),
            RequiredPoint(
                point="运费承担条款",
                any_of=[EvidenceRef(document="售后制度", chunk_id="after#3", quote="运费由买家承担")],
            ),
        ],
    )


def test_a2_partial_evidence_counts_once_even_if_repeated() -> None:
    item = _item()
    sources = [Source(chunk_id="after#3"), Source(chunk_id="after#3"), Source(chunk_id="after#3")]

    hits = score_points(item, sources)

    assert sum(1 for h in hits if h.hit) == 1
    assert coverage(hits) == 0.5
    assert [h.point for h in hits if not h.hit] == ["质量例外条款"]


def test_a3_equivalent_chunk_hits_the_point() -> None:
    item = _item()
    sources = [Source(chunk_id="quality#2")]

    hits = score_points(item, sources)

    assert coverage(hits) == 0.5
    assert hits[0].hit is True
    assert hits[0].matched == "quality#2"


def test_full_coverage_requires_every_point() -> None:
    item = _item()
    assert fully_covered(score_points(item, [Source(chunk_id="after#3"), Source(chunk_id="after#7")]))
    assert not fully_covered(score_points(item, [Source(chunk_id="after#7")]))
