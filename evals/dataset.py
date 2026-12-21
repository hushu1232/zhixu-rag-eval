"""读标注、做体检。体检的目的只有一个：别让一版错标注把整张报告变成噪声。"""

from __future__ import annotations

import json
from pathlib import Path

from evals.models import Dataset, Kind

EXPECTED_SHAPE: dict[Kind, int] = {"single_clause": 5, "cross_clause": 11, "insufficient": 4}


def load(path: Path) -> Dataset:
    return Dataset.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


def check(ds: Dataset, strict_shape: bool = False) -> tuple[list[str], list[str]]:
    """返回 (错误, 提示)。错误会让评测停下，提示只提醒。"""
    errors: list[str] = []
    warnings: list[str] = []

    if not ds.doc_snapshot.strip():
        errors.append("缺少 doc_snapshot：没有文档版本，就无法判断标注是否还对应这批资料")

    for it in ds.items:
        for p in it.required_evidence:
            for ref in p.any_of:
                if not ref.chunk_id.strip():
                    errors.append(f"{it.id}/{p.point}: chunk_id 为空")
                if ref.document and not ref.quote:
                    warnings.append(f"{it.id}/{p.point}: {ref.document} 没有 quote，人工复核时定位会慢")

    counts = {k: sum(1 for it in ds.items if it.kind == k) for k in EXPECTED_SHAPE}
    total = len(ds.items)
    if strict_shape:
        if total != 20:
            warnings.append(f"本轮约定 20 道，当前 {total} 道")
        for kind, want in EXPECTED_SHAPE.items():
            if counts[kind] != want:
                warnings.append(f"{kind} 约定 {want} 道，当前 {counts[kind]} 道")
    else:
        if counts["insufficient"] == 0:
            warnings.append("没有资料不足题：这版报告将看不到「该说不知道时有没有乱答」")
        if counts["cross_clause"] == 0:
            warnings.append("没有跨条款题：这版报告很可能看不出两种检索方法的差别")

    if ds.synthetic:
        warnings.append("这是合成示例数据，只能验证报告与核对逻辑，不能当作企业实测结果")

    return errors, warnings


def summary_lines(ds: Dataset) -> list[str]:
    counts = {k: sum(1 for it in ds.items if it.kind == k) for k in EXPECTED_SHAPE}
    label = {"single_clause": "单条款", "cross_clause": "跨条款", "insufficient": "资料不足"}
    body = "｜".join(f"{label[k]} {counts[k]}" for k in EXPECTED_SHAPE)
    return [f"题目 {len(ds.items)} 道：{body}", f"文档版本：{ds.doc_snapshot or '未填'}"]
