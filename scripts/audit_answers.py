"""核查答案里的关键数字能否在自己的引用来源中找到。

只做一件事：把答案中出现的「数字+单位」（如 36小时、98天、300%）逐个拿到 sources 的原文里找。
找不到就标出来——这不等于模型错了（可能来源里有等价表述），但属于必须人工看一眼的线索。

    ZHIXU_PASSWORD=... python scripts/audit_answers.py --top-k 5
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals import dataset as ds_mod  # noqa: E402
from evals.client import from_env  # noqa: E402

# 数字 + 常见计量单位；忽略「第三十八条」这类条文序号与「[1]」这类角标
NUM = re.compile(r"(\d+(?:\.\d+)?)\s*(天|小时|个月|月|年|%|％|倍|元|日|周)")
ART = re.compile(r"第[一二三四五六七八九十百零〇\d]+条")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="data/dataset.json")
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--no-rerank", action="store_true")
    args = ap.parse_args()

    ds = ds_mod.load(Path(args.dataset))
    chunks = {str(c["id"]): c["content"]
              for c in json.loads(Path("data/chunks_full.json").read_text(encoding="utf-8"))}
    client = from_env()
    flagged = []
    try:
        for item in ds.items:
            out = client.ask(item.question, strategy="hybrid", top_k=args.top_k,
                             rerank=not args.no_rerank)
            answer = out.answer.strip()
            texts = " ".join(chunks.get(str(s.chunk_id), "") for s in out.sources)
            nums = {m.group(0).strip() for m in NUM.finditer(answer)}
            missing = sorted(n for n in nums
                             if re.sub(r"[^\d.]", "", n) not in texts)
            tag = "拒答" if ("无法支持" in answer or "没有找到" in answer) else "作答"
            print(f"[{item.id}] {tag}｜来源 {len(out.sources)} 条｜数字 {len(nums)} 个"
                  f"｜无来源支撑 {len(missing)} 个")
            if missing:
                print(f"      可疑数字：{'、'.join(missing)}")
                flagged.append((item.id, missing, answer))
            print(f"      答：{answer[:110].replace(chr(10), ' ')}")
    finally:
        client.close()

    print(f"\n合计 {len(ds.items)} 题，出现「数字在引用来源中找不到」的 {len(flagged)} 题")
    for qid, missing, _ in flagged:
        print(f"  - {qid}: {'、'.join(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
