"""四条命令：查通路、体检标注、跑真实服务、看合成示例。

    python -m evals.cli doctor
    python -m evals.cli validate --dataset examples/dataset.synthetic.json
    python -m evals.cli demo --out reports
    python -m evals.cli run --dataset data/dataset.json --top-k 5

`doctor` / `run` 需要真实账号：先设 `SUWEN_PASSWORD`，可选 `SUWEN_BASE_URL` / `SUWEN_USERNAME`。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from evals import dataset as ds_mod
from evals import report
from evals.compare import LABELS, run_all
from evals.fake_client import FakeClient, synthetic_script
from evals.models import Dataset


def _print_progress(result) -> None:
    cells = []
    for strategy in ("hybrid", "multihop"):
        outcome = result.outcomes[strategy]
        if outcome.status != "ok":
            cells.append(f"{LABELS[strategy]} 失败")
        elif result.kind == "insufficient":
            cells.append(f"{LABELS[strategy]} 已作答")
        else:
            hits = result.hits.get(strategy, [])
            cells.append(f"{LABELS[strategy]} {sum(1 for h in hits if h.hit)}/{len(hits)}")
    print(f"  {result.item_id}  " + "｜".join(cells), file=sys.stderr)


def _validate(path: Path, strict: bool) -> int:
    ds = ds_mod.load(path)
    errors, warnings = ds_mod.check(ds, strict_shape=strict)
    for line in ds_mod.summary_lines(ds):
        print(line)
    for line in warnings:
        print(f"提示：{line}")
    for line in errors:
        print(f"错误：{line}", file=sys.stderr)
    if errors:
        return 2
    print("标注体检通过")
    return 0


def _demo(out: Path) -> int:
    ds = ds_mod.load(Path("examples/dataset.synthetic.json"))
    results = run_all(FakeClient(synthetic_script()), ds, on_progress=_print_progress)
    meta = {"服务": "合成示例（未连接溯文）", "参数": "topK=8｜rerank=关｜queryExpansion=关"}
    text = report.build(ds, results, meta, show_quotes=False)
    path = report.save(text, out, "demo-evidence.md")
    print(f"报告：{path}")
    return 0


def _run(args: argparse.Namespace) -> int:
    ds = ds_mod.load(Path(args.dataset))
    errors, warnings = ds_mod.check(ds, strict_shape=args.strict_shape)
    for line in warnings:
        print(f"提示：{line}")
    if errors:
        for line in errors:
            print(f"错误：{line}", file=sys.stderr)
        return 2

    if args.doc_snapshot and ds.doc_snapshot and args.doc_snapshot != ds.doc_snapshot:
        print(
            f"文档版本不一致：标注为 {ds.doc_snapshot}，当前为 {args.doc_snapshot}。\n"
            f"          文档重建后片段编号可能已变，本轮结果不可比——请先核对标注再跑。",
            file=sys.stderr,
        )
        return 2

    from evals.client import SuWenError, from_env

    try:
        client = from_env(base_url=args.base_url or None, username=args.username or None)
    except SuWenError as exc:
        print(f"[client] {exc}", file=sys.stderr)
        return 2

    params = {
        "top_k": args.top_k,
        "rerank": args.rerank,
        "query_expansion": args.query_expansion,
    }
    try:
        results = run_all(client, ds, on_progress=_print_progress, **params)
    finally:
        client.close()

    meta = {
        "服务": client.base,
        "参数": f"topK={args.top_k}｜rerank={'开' if args.rerank else '关'}｜"
        f"queryExpansion={'开' if args.query_expansion else '关'}",
    }
    text = report.build(ds, results, meta, show_quotes=args.show_quotes)
    name = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-evidence.md"
    path = report.save(text, Path(args.out), name)
    print(f"报告：{path}")
    return 0


def _doctor(args: argparse.Namespace) -> int:
    """只查通路：登录 → 空间 → 文档 → 两种策略各检索一次。

    不生成答案、不写报告、不计分。用途是确认「能不能拿到片段编号」，
    避免在没有通路的情况下白跑 24 次成对题目。
    """
    from evals.client import SuWenError, from_env

    try:
        client = from_env(base_url=args.base_url or None, username=args.username or None)
    except SuWenError as exc:
        print(f"[配置] {exc}", file=sys.stderr)
        print("       请在本地配置测试账号的 SUWEN_PASSWORD 环境变量。",
              file=sys.stderr)
        return 2

    try:
        print(f"[1/5] 登录 {client.base}")
        me = client.me()
        roles = me.get("roles") or me.get("roleCodes") or []
        perms = me.get("permissions") or []
        print(f"      {me.get('username') or me.get('realName') or '未知账号'}"
              f"｜角色 {len(roles)} 个｜权限 {len(perms)} 项")

        print("[2/5] 知识空间")
        spaces = client.spaces()
        if not spaces:
            print("      没有可用的知识空间——种子数据未执行？", file=sys.stderr)
            return 3
        for space in spaces:
            print(f"      {space.get('name')}｜id={space.get('id')}｜文档 {space.get('documentCount', 0)} 篇")
        kb_id = args.kb_id or str(spaces[0].get("id"))

        print("[3/5] 文档")
        docs = client.documents(kb_id)
        print(f"      当前空间 {len(docs)} 篇")
        if args.upload:
            path = Path(args.upload)
            if not path.is_file():
                print(f"      要上传的文件不存在：{path}", file=sys.stderr)
                return 2
            created = client.upload(path, kb_id, ["ROLE_USER"])
            print(f"      已上传 {path.name}｜文档 id={created.get('id')}")
            docs = client.documents(kb_id)
            print(f"      上传后 {len(docs)} 篇")
        if not docs:
            print("      空间内没有文档，检索必然 0 结果；先加文档再看通路。", file=sys.stderr)

        modes: dict[str, str] = {}
        for index, strategy in enumerate(("hybrid", "multihop"), start=4):
            print(f"[{index}/5] 检索通路 {strategy}")
            body = client.search(args.question, strategy, top_k=args.top_k)
            modes[strategy] = str(body.get("mode") or "")
            sources = body.get("sources") or []
            warnings = body.get("warnings") or []
            print(f"      mode={modes[strategy] or '未知'}｜来源 {len(sources)} 条"
                  f"｜提示 {len(warnings)} 条｜耗时步数 {len(body.get('trace') or [])}")
            for warning in warnings[:3]:
                print(f"      · {warning}")
            for row in sources[:5]:
                score = row.get("score")
                shown = f"{score:.3f}" if isinstance(score, (int, float)) else "-"
                print(f"      #{row.get('id')}｜{str(row.get('title'))[:24]}｜{shown}"
                      f"｜{'/'.join(row.get('channels') or []) or '-'}")
            if not sources:
                print("      （无来源：文档为空或关键词完全不命中）")
    except SuWenError as exc:
        print(f"[接口] {exc}", file=sys.stderr)
        return 3
    finally:
        client.close()

    print("[5/5] 结论")
    if modes.get("hybrid") == "extract":
        print("      后端没有模型 key（mode=extract）：BM25 与片段编号可用，"
              "但 multihop 会退化成单查询，两种策略结果会相同——此时不能出对照结论。")
    elif modes.get("hybrid") == "model":
        print("      后端有模型 key（mode=model）：两种策略走的确实是不同路径，可以进入真实题集。")
    else:
        print("      未能判定 mode，检查后端日志。")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="evals.cli", description="溯文证据评测")
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("validate", help="检查标注是否自洽、是否够用于对比")
    v.add_argument("--dataset", required=True)
    v.add_argument("--strict-shape", action="store_true", help="按 20 道题（5/11/4）检查分布并给出提示")

    d = sub.add_parser("demo", help="用合成示例跑通报告，不连接溯文")
    d.add_argument("--out", default="reports")

    doc = sub.add_parser("doctor", help="只查通路：登录、文档、两种策略各检索一次")
    doc.add_argument("--base-url", default="")
    doc.add_argument("--username", default="")
    doc.add_argument("--kb-id", default="")
    doc.add_argument("--upload", default="", help="可选：先上传这份文档，再检索")
    doc.add_argument("--question", default="如何建立语义索引")
    doc.add_argument("--top-k", type=int, default=8)

    r = sub.add_parser("run", help="连接溯文，成对跑真实题目")
    r.add_argument("--dataset", required=True)
    r.add_argument("--doc-snapshot", default="")
    r.add_argument("--out", default="reports")
    r.add_argument("--top-k", type=int, default=8)
    r.add_argument("--rerank", action="store_true")
    r.add_argument("--query-expansion", action="store_true")
    r.add_argument("--show-quotes", action="store_true")
    r.add_argument("--base-url", default="")
    r.add_argument("--username", default="")
    r.add_argument("--strict-shape", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "validate":
        return _validate(Path(args.dataset), args.strict_shape)
    if args.cmd == "demo":
        return _demo(Path(args.out))
    if args.cmd == "doctor":
        return _doctor(args)
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
