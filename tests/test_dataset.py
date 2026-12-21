"""标注体检：不合规的标注要在跑服务之前挡下来。"""

from __future__ import annotations

from evals import dataset as ds_mod
from evals.models import Absence, Dataset, EvidenceRef, Item, RequiredPoint


def _ok_item() -> Item:
    return Item(
        id="x1",
        kind="single_clause",
        question="退货运费谁付？",
        reference_points=["运费由买家承担"],
        required_evidence=[
            RequiredPoint(point="运费条款", any_of=[EvidenceRef(document="售后制度", chunk_id="a#1", quote="文案")])
        ],
    )


def test_missing_doc_snapshot_is_an_error() -> None:
    ds = Dataset(doc_snapshot="", items=[_ok_item()])
    errors, _ = ds_mod.check(ds)
    assert any("doc_snapshot" in e for e in errors)


def test_insufficient_item_must_not_carry_evidence() -> None:
    try:
        Item(
            id="x2",
            kind="insufficient",
            question="跨境运费？",
            absence=Absence(fact="跨境运费", scope="可见文档"),
            required_evidence=[
                RequiredPoint(point="不该有", any_of=[EvidenceRef(document="d", chunk_id="c#1")])
            ],
        )
    except ValueError as exc:
        assert "required_evidence" in str(exc)
    else:
        raise AssertionError("资料不足题带依据应被拒绝")


def test_duplicate_point_is_rejected() -> None:
    try:
        Item(
            id="x3",
            kind="cross_clause",
            question="q",
            reference_points=["p"],
            required_evidence=[
                RequiredPoint(point="同一件事", any_of=[EvidenceRef(document="d", chunk_id="c#1")]),
                RequiredPoint(point="同一件事", any_of=[EvidenceRef(document="d", chunk_id="c#2")]),
            ],
        )
    except ValueError as exc:
        assert "重复" in str(exc) or "两次" in str(exc)
    else:
        raise AssertionError("重复 point 应被拒绝")


def test_shape_warning_for_small_sample() -> None:
    ds = Dataset(doc_snapshot="v1", items=[_ok_item()])
    _, warnings = ds_mod.check(ds, strict_shape=True)
    # 只要求「样本量与约定不符」有提示，不绑定具体数字，避免改题量就要改测试
    assert any("约定" in w for w in warnings)
