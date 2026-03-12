"""第三方 API 供应商请求转发。"""
import logging
import time
from typing import AsyncIterator, Tuple

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = httpx.Timeout(connect=10, read=120, write=30, pool=5)


async def forward_chat(
    client: httpx.AsyncClient,
    provider,
    model_id: str,
    payload: dict,
) -> dict:
    """OpenAI-compat chat completions（非流式）。"""
    url = f"{provider.base_url}/chat/completions"
    req = {**payload, "model": model_id}
    headers = _auth_headers(provider)
    resp = await client.post(url, json=req, headers=headers, timeout=_DEFAULT_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


async def stream_chat(
    client: httpx.AsyncClient,
    provider,
    model_id: str,
    payload: dict,
) -> AsyncIterator[bytes]:
    """OpenAI-compat chat completions（流式），yield raw SSE bytes。"""
    url = f"{provider.base_url}/chat/completions"
    req = {**payload, "model": model_id, "stream": True}
    headers = _auth_headers(provider)
    async with client.stream("POST", url, json=req, headers=headers, timeout=_DEFAULT_TIMEOUT) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes():
            if chunk:
                yield chunk


async def stream_chat_lines(
    client: httpx.AsyncClient,
    provider,
    model_id: str,
    payload: dict,
) -> AsyncIterator[str]:
    """OpenAI-compat chat completions（流式），逐行 yield（跳过空行）。
    使用 aiter_lines() 确保每次 yield 是完整的 SSE 行，无需手动 \\n\\n 缓冲。
    """
    url = f"{provider.base_url}/chat/completions"
    req = {**payload, "model": model_id, "stream": True}
    headers = _auth_headers(provider)
    async with client.stream("POST", url, json=req, headers=headers, timeout=_DEFAULT_TIMEOUT) as resp:
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            if line:
                yield line


def _parse_anthropic_sse(raw: bytes) -> dict:
    """将 Anthropic SSE 流字节解析为完整的 Messages 响应对象（用于强制流式返回的供应商）。"""
    import json
    msg: dict = {"id": "", "type": "message", "role": "assistant",
                 "model": "", "content": [], "stop_reason": None,
                 "stop_sequence": None, "usage": {}}
    current_blocks: dict[int, dict] = {}

    for line in raw.decode(errors="ignore").splitlines():
        if not line.startswith("data: "):
            continue
        data_str = line[6:].strip()
        if not data_str or data_str == "[DONE]":
            continue
        try:
            ev = json.loads(data_str)
        except Exception:
            continue

        ev_type = ev.get("type")
        if ev_type == "message_start":
            m = ev.get("message", {})
            msg["id"] = m.get("id", "")
            msg["model"] = m.get("model", "")
            if m.get("usage"):
                msg["usage"].update(m["usage"])
        elif ev_type == "content_block_start":
            idx = ev.get("index", 0)
            current_blocks[idx] = dict(ev.get("content_block", {}))
        elif ev_type == "content_block_delta":
            idx = ev.get("index", 0)
            delta = ev.get("delta", {})
            blk = current_blocks.get(idx)
            if blk:
                if delta.get("type") == "text_delta":
                    blk["text"] = blk.get("text", "") + delta.get("text", "")
                elif delta.get("type") == "input_json_delta":
                    blk["input"] = blk.get("input", "") + delta.get("partial_json", "")
        elif ev_type == "content_block_stop":
            idx = ev.get("index", 0)
            if idx in current_blocks:
                blk = current_blocks.pop(idx)
                # parse accumulated input JSON for tool_use blocks
                if blk.get("type") == "tool_use" and isinstance(blk.get("input"), str):
                    try:
                        blk["input"] = json.loads(blk["input"])
                    except Exception:
                        blk["input"] = {}
                msg["content"].append(blk)
        elif ev_type == "message_delta":
            delta = ev.get("delta", {})
            if delta.get("stop_reason"):
                msg["stop_reason"] = delta["stop_reason"]
            if delta.get("stop_sequence") is not None:
                msg["stop_sequence"] = delta["stop_sequence"]
            if ev.get("usage"):
                msg["usage"].update(ev["usage"])

    return msg


async def forward_messages(
    client: httpx.AsyncClient,
    provider,
    model_id: str,
    payload: dict,
) -> dict:
    """Anthropic-compat messages（非流式）。
    兼容强制返回 SSE 的供应商（如 CodexManager）：检测 text/event-stream 响应并解析。
    """
    url = f"{provider.base_url}/messages"
    req = {**payload, "model": model_id}
    headers = _anthropic_headers(provider)
    resp = await client.post(url, json=req, headers=headers, timeout=_DEFAULT_TIMEOUT)
    resp.raise_for_status()
    ct = resp.headers.get("content-type", "")
    if "text/event-stream" in ct or not resp.content:
        return _parse_anthropic_sse(resp.content)
    return resp.json()


async def stream_messages(
    client: httpx.AsyncClient,
    provider,
    model_id: str,
    payload: dict,
) -> AsyncIterator[bytes]:
    url = f"{provider.base_url}/messages"
    req = {**payload, "model": model_id, "stream": True}
    headers = _anthropic_headers(provider)
    async with client.stream("POST", url, json=req, headers=headers, timeout=_DEFAULT_TIMEOUT) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes():
            if chunk:
                yield chunk


async def stream_messages_lines(
    client: httpx.AsyncClient,
    provider,
    model_id: str,
    payload: dict,
) -> AsyncIterator[str]:
    """Anthropic messages（流式），逐行 yield（跳过空行和 event: 前缀行），
    仅 yield 包含实际 data 的行。
    """
    url = f"{provider.base_url}/messages"
    req = {**payload, "model": model_id, "stream": True}
    headers = _anthropic_headers(provider)
    async with client.stream("POST", url, json=req, headers=headers, timeout=_DEFAULT_TIMEOUT) as resp:
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            if line:
                yield line


async def fetch_models(client: httpx.AsyncClient, provider) -> list[str]:
    """自动获取供应商支持的模型列表（GET /models）。"""
    url = f"{provider.base_url}/models"
    headers = _auth_headers(provider)
    try:
        resp = await client.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        return [m["id"] for m in data.get("data", [])]
    except Exception as exc:
        logger.warning("fetch_models failed for %s: %s", provider.name, exc)
        return []


async def test_model(
    client: httpx.AsyncClient,
    provider,
    model_id: str,
) -> Tuple[bool, str, int]:
    """测试模型可用性。返回 (ok, message, latency_ms)。"""
    headers = _auth_headers(provider)
    try:
        t0 = time.time()
        if provider.provider_type == "anthropic":
            url = f"{provider.base_url}/messages"
            payload = {
                "model": model_id,
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 1,
            }
        else:
            url = f"{provider.base_url}/chat/completions"
            payload = {
                "model": model_id,
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 1,
            }
        resp = await client.post(url, json=payload, headers=headers, timeout=20)
        latency_ms = int((time.time() - t0) * 1000)
        if resp.status_code < 400:
            return True, f"OK ({latency_ms}ms)", latency_ms
        return False, f"HTTP {resp.status_code} ({url}): {resp.text[:200]}", latency_ms
    except Exception as exc:
        return False, str(exc)[:300], 0


def _auth_headers(provider) -> dict:
    if provider.provider_type == "anthropic":
        return _anthropic_headers(provider)
    return {
        "Authorization": f"Bearer {provider.api_key}",
        "Content-Type": "application/json",
    }


def _anthropic_headers(provider) -> dict:
    return {
        "x-api-key": provider.api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
