"""SSE 解析：溯文返回 step / sources / token / done 时，要能正确落到结果里。"""

from __future__ import annotations

import httpx
import pytest

from evals.client import SuWenClient, SuWenError, ZhixuClient, ZhixuError, from_env


def test_client_configuration_migrates_as_a_group(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ZhixuClient is SuWenClient and ZhixuError is SuWenError
    for key in ("BASE_URL", "USERNAME", "PASSWORD", "TIMEOUT"):
        monkeypatch.delenv("SUWEN_" + key, raising=False)
    monkeypatch.setenv("ZHIXU_BASE_URL", "https://legacy.example.test")
    monkeypatch.setenv("ZHIXU_USERNAME", "legacy")
    monkeypatch.setenv("ZHIXU_PASSWORD", "test-old")
    monkeypatch.setenv("ZHIXU_TIMEOUT", "42")
    with from_env() as client:
        assert (client.base, client.username, client._timeout) == ("https://legacy.example.test", "legacy", 42)
    monkeypatch.setenv("SUWEN_BASE_URL", "https://suwen.example.test")
    with pytest.raises(SuWenError, match="SUWEN_PASSWORD"):
        from_env()
    monkeypatch.setenv("SUWEN_PASSWORD", "test-new")
    with from_env() as client:
        assert (client.base, client.username, client._timeout) == ("https://suwen.example.test", "admin", 180)
        assert client._password == "test-new"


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

    client = SuWenClient("http://example.test", "u", "p")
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

    client = SuWenClient("http://example.test", "u", "p")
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

    client = SuWenClient("http://example.test", "u", "p")
    client._http = httpx.Client(transport=httpx.MockTransport(handler))

    outcome = client.ask("q", strategy="hybrid")

    assert outcome.status == "failed"
    assert "done" in outcome.error
