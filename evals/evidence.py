"""把「交到模型手里的片段」和「标注的必要依据」对一遍。

两条口径写死在这里，避免每个报告各算各的：
1. 一条必需事实只计一次——同一片段重复返回、或同一 clause 的两种表述都回来，都不加分。
2. 只看最终 sources。初步召回但被筛掉、没进上下文的片段不算「找到了」。
"""

from __future__ import annotations

from evals.models import Item, PointHit, Source


def score_points(item: Item, sources: list[Source]) -> list[PointHit]:
    ids = {s.chunk_id for s in sources if s.chunk_id}
    hits: list[PointHit] = []
    for point in item.required_evidence:
        matched = next((ref.chunk_id for ref in point.any_of if ref.chunk_id in ids), None)
        hits.append(PointHit(point=point.point, hit=matched is not None, matched=matched))
    return hits


def coverage(hits: list[PointHit]) -> float | None:
    if not hits:
        return None
    return sum(1 for h in hits if h.hit) / len(hits)


def fully_covered(hits: list[PointHit]) -> bool:
    return bool(hits) and all(h.hit for h in hits)
