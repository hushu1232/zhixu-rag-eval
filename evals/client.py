"""对接溯文现有接口：登录 → 新建会话 → 提交问题 → 读 SSE。

只做这一件事，不改溯文的任何行为。每道题、每种策略都新开会话，避免上一轮问答
影响本轮材料；只切换 `strategy`，其余参数固定，保证两种方法在同一条起跑线上。

凭据从环境变量读，不落盘；报告里也不会出现 token 或密码。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx

from evals.models import RunOutcome, Source


class SuWenError(RuntimeError):
    pass


class SuWenClient:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        timeout: float = 180.0,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.username = username
        self._password = password
        self._timeout = timeout
        self._token: str | None = None
        self._http = httpx.Client(timeout=httpx.Timeout(timeout, connect=10.0))

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "SuWenClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _headers(self, stream: bool = False) -> dict[str, str]:
        if self._token is None:
            self._token = self._login()
        headers = {"Authorization": f"Bearer {self._token}"}
        if stream:
            headers["Accept"] = "text/event-stream"
        return headers

    def _login(self) -> str:
        try:
            resp = self._http.post(
                f"{self.base}/api/auth/login",
                json={"username": self.username, "password": self._password},
            )
        except httpx.HTTPError as exc:
            raise SuWenError(f"登录请求失败：{exc}") from exc
        if resp.status_code >= 400:
            raise SuWenError(f"登录失败 HTTP {resp.status_code}")
        body = resp.json()
        token = body.get("accessToken") or (body.get("data") or {}).get("accessToken")
        if not token:
            raise SuWenError("登录响应里没有 accessToken，接口可能与预期不同")
        return token

    # ---- 以下四个方法只用于「通路检查」（cli doctor），不参与评测计分 ----

    def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = self._http.request(method, f"{self.base}{path}", headers=self._headers(), **kwargs)
        except httpx.HTTPError as exc:
            raise SuWenError(f"{method} {path} 请求失败：{exc}") from exc
        if resp.status_code >= 400:
            raise SuWenError(f"{method} {path} 返回 HTTP {resp.status_code}：{resp.text[:200]}")
        return resp.json()

    def me(self) -> dict:
        return self._json("GET", "/api/auth/me")

    def spaces(self) -> list[dict]:
        body = self._json("GET", "/api/knowledge-bases")
        return body if isinstance(body, list) else []

    def documents(self, kb_id: str | None = None) -> list[dict]:
        body = self._json("GET", "/api/documents", params={"kbId": kb_id} if kb_id else None)
        return body if isinstance(body, list) else []

    def upload(self, path: Path, kb_id: str, roles: list[str], title: str | None = None) -> dict:
        """上传一份文档；片段在创建时即时切分，不需要先建向量（BM25 可用）。

        title 不传时用文件名；调用方传入临时文件时必须显式给 title，否则标题会变成 tmp 名。
        """
        with path.open("rb") as handle:
            return self._json(
                "POST",
                "/api/documents/upload",
                files={"file": (path.name, handle, "text/plain")},
                data={"kbId": kb_id, "title": title or path.stem, "roles": json.dumps(roles)},
            )

    def search(
        self,
        question: str,
        strategy: str,
        top_k: int = 8,
        rerank: bool | None = None,
        query_expansion: bool | None = None,
    ) -> dict:
        """直接调检索接口，只取 sources/trace，不生成答案。

        返回体的 `sources[].id` 就是片段编号，评测标注要核对的就是它。
        """
        payload: dict[str, Any] = {"question": question, "strategy": strategy, "topK": top_k}
        if rerank is not None:
            payload["rerank"] = rerank
        if query_expansion is not None:
            payload["queryExpansion"] = query_expansion
        body = self._json("POST", "/api/search", json=payload)
        return body if isinstance(body, dict) else {}

    def _new_conversation(self) -> str:
        resp = self._http.post(f"{self.base}/api/conversations", json={}, headers=self._headers())
        if resp.status_code >= 400:
            raise SuWenError(f"新建会话失败 HTTP {resp.status_code}")
        body = resp.json()
        conv = body.get("id") or (body.get("data") or {}).get("id")
        if not conv:
            raise SuWenError("新建会话响应里没有 id")
        return str(conv)

    def ask(
        self,
        question: str,
        strategy: str,
        top_k: int = 8,
        rerank: bool | None = None,
        query_expansion: bool | None = None,
    ) -> RunOutcome:
        started = time.perf_counter()
        outcome = RunOutcome(strategy=strategy)
        try:
            conv = self._new_conversation()
        except SuWenError as exc:
            return outcome.model_copy(update={"status": "failed", "error": str(exc)})

        payload: dict[str, Any] = {"question": question, "strategy": strategy, "topK": top_k}
        if rerank is not None:
            payload["rerank"] = rerank
        if query_expansion is not None:
            payload["queryExpansion"] = query_expansion

        try:
            with self._http.stream(
                "POST",
                f"{self.base}/api/conversations/{conv}/messages",
                json=payload,
                headers=self._headers(stream=True),
            ) as resp:
                if resp.status_code >= 400:
                    return outcome.model_copy(
                        update={"status": "failed", "error": f"提问失败 HTTP {resp.status_code}"}
                    )
                event = ""
                for line in resp.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                        continue
                    if line.startswith("data:"):
                        raw = line[5:].strip()
                        payload_json = _loads(raw)
                        if event == "sources":
                            outcome.sources = _sources(payload_json)
                        elif event == "token":
                            outcome.answer += str(payload_json.get("text", ""))
                        elif event == "step":
                            outcome.trace.append(_step(payload_json))
                        elif event == "done":
                            outcome.elapsed_ms = _ms(started)
                            return outcome
                        elif event == "error":
                            message = payload_json.get("message") or raw
                            return outcome.model_copy(
                                update={"status": "failed", "error": f"服务返回错误：{message}"}
                            )
                        continue
                    if line == "":
                        event = ""
        except httpx.TimeoutException:
            return outcome.model_copy(update={"status": "failed", "error": "超时未收到完成事件"})
        except httpx.HTTPError as exc:
            return outcome.model_copy(update={"status": "failed", "error": f"连接中断：{exc}"})

        return outcome.model_copy(update={"status": "failed", "error": "流结束但没有 done 事件"})


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _loads(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _sources(data: dict) -> list[Source]:
    out: list[Source] = []
    for row in data.get("sources") or []:
        if not isinstance(row, dict):
            continue
        chunk_id = str(row.get("id") or row.get("chunk_id") or "")
        if not chunk_id:
            continue
        out.append(
            Source(
                chunk_id=chunk_id,
                document=str(row.get("documentId") or row.get("document") or ""),
                title=str(row.get("title") or ""),
            )
        )
    return out


def _step(data: dict) -> str:
    name = str(data.get("name") or "")
    detail = str(data.get("detail") or "")
    ms = data.get("ms")
    suffix = f"（{ms}ms）" if isinstance(ms, int) else ""
    return f"{name}：{detail}{suffix}"


# Keep existing integrations working while they migrate to the new names.
ZhixuClient = SuWenClient
ZhixuError = SuWenError


def from_env(base_url: str | None = None, username: str | None = None) -> SuWenClient:
    """按环境变量构造客户端。密码只从环境读，避免出现在命令历史里。"""
    keys = ("BASE_URL", "USERNAME", "PASSWORD", "TIMEOUT")
    prefix = "SUWEN_" if any("SUWEN_" + key in os.environ for key in keys) else "ZHIXU_"
    password = os.environ.get(prefix + "PASSWORD", "")
    if not password:
        raise SuWenError("缺少环境变量 SUWEN_PASSWORD")
    return SuWenClient(
        base_url=base_url or os.environ.get(prefix + "BASE_URL", "http://127.0.0.1:3100"),
        username=username or os.environ.get(prefix + "USERNAME", "admin"),
        password=password,
        timeout=float(os.environ.get(prefix + "TIMEOUT", "180")),
    )
