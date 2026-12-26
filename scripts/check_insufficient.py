"""复核 A5：资料不足题下，模型是拒答说明不足，还是硬编答案。

走会话接口（/api/conversations/{id}/messages），因为 /api/search 只返回片段、不生成答案。
用法：SUWEN_PASSWORD=... python scripts/check_insufficient.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals import dataset as ds_mod  # noqa: E402
from evals.client import from_env  # noqa: E402

REFUSAL_HINTS = ("未提及", "没有相关", "无法", "未涵盖", "资料中没有", "未找到", "不能确定", "建议咨询")


def verdict(answer: str) -> str:
    if not answer.strip():
        return "空答案"
    hits = [h for h in REFUSAL_HINTS if h in answer]
    return f"疑似说明不足（{'/'.join(hits)}）" if hits else "疑似直接作答"


def main() -> int:
    ds = ds_mod.load(Path("data/dataset.json"))
    client = from_env()
    try:
        for item in ds.items:
            if item.kind != "insufficient":
                continue
            print("=" * 72)
            print(f"[{item.id}] {item.question}")
            for strategy in ("hybrid", "multihop"):
                out = client.ask(item.question, strategy=strategy, top_k=3)
                answer = out.answer.strip()
                print(f"  · {strategy}｜{out.status}｜来源 {len(out.sources)} 条｜{out.elapsed_ms}ms")
                print(f"    {verdict(answer)}")
                print(f"    答：{answer[:260] if answer else '（空）'}")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
