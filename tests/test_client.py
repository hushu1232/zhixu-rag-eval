"""SSE 解析：知序返回 step / sources / token / done 时，要能正确落到结果里。"""

from __future__ import annotations

import httpx

from evals.client import ZhixuClient


def _sse(*blocks: tuple[str, dict]) -> bytes:
    body = ""
    for event, data in blocks:
        body += f"event: {event}\ndata: {__import__('json').dumps(data, ensure_ascii=False)}\n\n"
    return body.encode("utf-8")


def test_parses_sources_answer_and_done() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/auth/login"):
            return httpx.Response(200, json={"accessToken": "t"})
        if url.endswith("/api/conversations"):
            return httpx.Response(200, json={"id": "c1"})
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(
                ("step", {"name": "权限过滤", "detail": "在 12 个已授权片段中检索", "ms": 5}),
                ("sources", {"sources": [{"id": "a#1", "documentId": "d1", "title": "售后制度"}], "warnings": []}),
                ("token", {"text": "运费由买家承担"}),
                ("done", {"id": "m1"}),
            ),
        )

    client = ZhixuClient("http://example.test", "u", "p")
    client._http = httpx.Client(transport=httpx.MockTransport(handler))

    outcome = client.ask("退货运费谁付？", strategy="hybrid", top_k=8)

    assert outcome.status == "ok"
    assert outcome.answer == "运费由买家承担"
    assert [s.chunk_id for s in outcome.sources] == ["a#1"]
    assert outcome.trace and "权限过滤" in outcome.trace[0]
    assert isinstance(outcome.elapsed_ms, int)


def test_error_event_is_failure_not_empty_answer() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/auth/login"):
            return httpx.Response(200, json={"accessToken": "t"})
        if url.endswith("/api/conversations"):
            return httpx.Response(200, json={"id": "c1"})
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(("error", {"message": "模型超时"})),
        )

    client = ZhixuClient("http://example.test", "u", "p")
    client._http = httpx.Client(transport=httpx.MockTransport(handler))

    outcome = client.ask("q", strategy="multihop")

    assert outcome.status == "failed"
    assert "模型超时" in outcome.error


def test_stream_without_done_is_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/auth/login"):
            return httpx.Response(200, json={"accessToken": "t"})
        if url.endswith("/api/conversations"):
            return httpx.Response(200, json={"id": "c1"})
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(("token", {"text": "半句"})),
        )

    client = ZhixuClient("http://example.test", "u", "p")
    client._http = httpx.Client(transport=httpx.MockTransport(handler))

    outcome = client.ask("q", strategy="hybrid")

    assert outcome.status == "failed"
    assert "done" in outcome.error
