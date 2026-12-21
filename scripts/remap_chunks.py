"""把数据集里的片段编号重映射到重建后的切片上。

切片规则从固定窗口改为按条对齐后，片段编号全部变了。标注的依据是原文短句，
所以按「同一份文档里，哪个片段包含这段原文」重新定位，而不是重标一遍。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data" / "chunks_full.json"
DATASET = ROOT / "data" / "dataset.json"


def norm(text: str) -> str:
    """去掉空白与全角空格，便于跨换行比较。"""
    return re.sub(r"[\s\u3000]+", "", text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="写回 dataset.json")
    ap.add_argument("--doc-snapshot", help="重建后语料的版本标识，写回时必填")
    ap.add_argument("--chunks", default=str(CHUNKS))
    ap.add_argument("--dataset", default=str(DATASET))
    args = ap.parse_args()
    if args.write and not (args.doc_snapshot or "").strip():
        ap.error("写回前请使用 --doc-snapshot 指定新的语料版本")

    chunks = json.loads(Path(args.chunks).read_text(encoding="utf-8"))
    by_doc: dict[str, list[dict]] = defaultdict(list)
    for chunk in chunks:
        by_doc[chunk["title"]].append(chunk)
    for items in by_doc.values():
        items.sort(key=lambda c: c["position"])

    data = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    missing: list[tuple[str, str, str]] = []
    changed = same = 0

    for item in data["items"]:
        for point in item.get("required_evidence", []):
            refs = []
            for ref in point["any_of"]:
                doc, quote = ref["document"], norm(ref["quote"])
                hits = [c for c in by_doc.get(doc, []) if quote and quote in norm(c["content"])]
                if not hits:
                    missing.append((item["id"], doc, ref["quote"][:28]))
                    refs.append(ref)
                    continue
                for chunk in hits:
                    new_ref = {"document": doc, "chunk_id": str(chunk["id"]),
                               "quote": ref["quote"]}
                    if new_ref["chunk_id"] != str(ref["chunk_id"]):
                        changed += 1
                    else:
                        same += 1
                    refs.append(new_ref)
            # 同一要点内去重（两条 any_of 可能落到同一片）
            seen, uniq = set(), []
            for ref in refs:
                if ref["chunk_id"] not in seen:
                    seen.add(ref["chunk_id"])
                    uniq.append(ref)
            point["any_of"] = uniq

    print(f"重映射：变更 {changed} 条，原本就指向 {same} 条，找不到 {len(missing)} 条")
    for row in missing:
        print("  找不到：", row)

    if args.write and not missing:
        data["doc_snapshot"] = args.doc_snapshot.strip()
        Path(args.dataset).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("已写回", args.dataset)
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
