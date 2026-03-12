"""向 GitHub Copilot API 发起实际请求的代理层。

支持流式（SSE）和非流式两种模式。
支持 /chat/completions（大多数模型）和 /responses（codex 系列）两个 Copilot 端点。
"""
import json as _json
import logging
import uuid
from typing import Any, AsyncIterator, Optional

import httpx

from config import API_VERSION, COPILOT_VERSION, VSCODE_VERSION
from services.token_manager import AccountEntry, mark_no_license

logger = logging.getLogger(__name__)

_EDITOR_PLUGIN_VERSION = f"copilot-chat/{COPILOT_VERSION}"
_USER_AGENT = f"GitHubCopilotChat/{COPILOT_VERSION}"


def _copilot_base_url(account_type: str) -> str:
    if account_type == "individual":
        return "https://api.githubcopilot.com"
    return f"https://api.{account_type}.githubcopilot.com"


def _copilot_headers(entry: AccountEntry, vision: bool = False) -> dict:
    headers: dict[str, str] = {
        "Authorization": f"Bearer {entry.copilot_token}",
        "content-type": "application/json",
        "copilot-integration-id": "vscode-chat",
        "editor-version": f"vscode/{VSCODE_VERSION}",
        "editor-plugin-version": _EDITOR_PLUGIN_VERSION,
        "user-agent": _USER_AGENT,
        "openai-intent": "conversation-panel",
        "x-github-api-version": API_VERSION,
        "x-request-id": str(uuid.uuid4()),
        "x-vscode-user-agent-library-version": "electron-fetch",
    }
    if vision:
        headers["copilot-vision-request"] = "true"
    return headers


def _has_vision(payload: dict) -> bool:
    for msg in payload.get("messages", []):
        content = msg.get("content")
        if isinstance(content, list):
            if any(p.get("type") == "image_url" for p in content):
                return True
    return False


def _is_agent_call(payload: dict) -> bool:
    return any(
        msg.get("role") in ("assistant", "tool")
        for msg in payload.get("messages", [])
    )


def needs_responses_api(model: str) -> bool:
    """codex 系列模型只能通过 Copilot 的 /responses 端点访问。"""
    return "codex" in model.lower()


def _chat_to_responses_input(messages: list) -> list:
    """将 OpenAI Chat Completions messages 转换为 Responses API input 格式。"""
    result = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")

        if role in ("system", "developer"):
            result.append({"role": role, "content": content or ""})

        elif role == "user":
            if isinstance(content, str):
                result.append({"role": "user", "content": [{"type": "input_text", "text": content}]})
            elif isinstance(content, list):
                parts = []
                for block in content:
                    btype = block.get("type")
                    if btype == "text":
                        parts.append({"type": "input_text", "text": block.get("text", "")})
                    elif btype == "image_url":
                        url = block.get("image_url", {})
                        if isinstance(url, dict):
                            url = url.get("url", "")
                        parts.append({"type": "input_image", "image_url": url})
                result.append({"role": "user", "content": parts or [{"type": "input_text", "text": ""}]})

        elif role == "assistant":
            tool_calls = msg.get("tool_calls")
            if tool_calls:
                for tc in tool_calls:
                    result.append({
                        "type": "function_call",
                        "call_id": tc.get("id", ""),
                        "name": tc["function"]["name"],
                        "arguments": tc["function"]["arguments"],
                    })
            else:
                text = content if isinstance(content, str) else ""
                result.append({"role": "assistant", "content": [{"type": "output_text", "text": text}]})

        elif role == "tool":
            result.append({
                "type": "function_call_output",
                "call_id": msg.get("tool_call_id", ""),
                "output": content or "",
            })
    return result


def _build_responses_payload(payload: dict) -> dict:
    """从 Chat Completions payload 构建 Responses API 请求体。"""
    rp: dict = {
        "model": payload["model"],
        "input": _chat_to_responses_input(payload.get("messages", [])),
    }
    if "max_tokens" in payload:
        rp["max_output_tokens"] = payload["max_tokens"]
    if "temperature" in payload:
        rp["temperature"] = payload["temperature"]
    if "top_p" in payload:
        rp["top_p"] = payload["top_p"]
    if "tools" in payload:
        rp["tools"] = [
            {
                "type": "function",
                "name": t["function"]["name"],
                "description": t["function"].get("description", ""),
                "parameters": t["function"].get("parameters", {}),
            }
            for t in payload["tools"]
            if t.get("type") == "function"
        ]
    return rp


async def stream_via_responses(
    client: httpx.AsyncClient,
    entry: AccountEntry,
    payload: dict,
) -> AsyncIterator[bytes]:
    """通过 Copilot /responses 端点流式请求，yield Chat Completions SSE 格式 bytes。"""
    model = payload.get("model", "")
    chat_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    base = {"id": chat_id, "object": "chat.completion.chunk", "model": model, "choices": []}
    rp = {**_build_responses_payload(payload), "stream": True}
    url = f"{_copilot_base_url(entry.account_type)}/responses"
    headers = {**_copilot_headers(entry), "X-Initiator": "user"}

    async with client.stream("POST", url, headers=headers, json=rp) as resp:
        if resp.status_code >= 400:
            body = await resp.aread()
            logger.error("Copilot /responses %d model=%s: %s", resp.status_code, model,
                         body.decode(errors="ignore")[:500])
            if resp.status_code == 403:
                import asyncio
                asyncio.create_task(mark_no_license(entry.account_id))
        resp.raise_for_status()

        tool_index: dict[str, int] = {}   # item_id → tool_calls index
        _tc_counter = 0

        async for line in resp.aiter_lines():
            s = line.strip()
            if not s or not s.startswith("data: "):
                continue
            data_s = s[6:]
            if data_s == "[DONE]":
                yield b"data: [DONE]\n\n"
                break
            try:
                evt = _json.loads(data_s)
            except Exception:
                continue

            etype = evt.get("type", "")

            # ── 文本 delta ──────────────────────────────────────────────────────
            if etype == "response.output_text.delta":
                chunk = {**base, "choices": [{"index": 0, "delta": {"content": evt.get("delta", "")}, "finish_reason": None}]}
                yield (f"data: {_json.dumps(chunk)}\n\n").encode()

            # ── 工具调用参数 delta ───────────────────────────────────────────────
            elif etype == "response.function_call_arguments.delta":
                iid = evt.get("item_id", "")
                idx = tool_index.get(iid, 0)
                chunk = {**base, "choices": [{"index": 0, "delta": {"tool_calls": [{"index": idx, "function": {"arguments": evt.get("delta", "")}}]}, "finish_reason": None}]}
                yield (f"data: {_json.dumps(chunk)}\n\n").encode()

            # ── 工具调用完成（工具名称等元数据）──────────────────────────────────
            elif etype == "response.output_item.added":
                item = evt.get("item", {})
                if item.get("type") == "function_call":
                    iid = item.get("id", "")
                    idx = _tc_counter
                    tool_index[iid] = idx
                    _tc_counter += 1
                    chunk = {**base, "choices": [{"index": 0, "delta": {"tool_calls": [{"index": idx, "id": item.get("call_id", iid), "type": "function", "function": {"name": item.get("name", ""), "arguments": ""}}]}, "finish_reason": None}]}
                    yield (f"data: {_json.dumps(chunk)}\n\n").encode()

            # ── 完成 ─────────────────────────────────────────────────────────────
            elif etype in ("response.completed", "response.incomplete"):
                response_obj = evt.get("response", {})
                usage = response_obj.get("usage", {})
                finish = "stop" if etype == "response.completed" else "length"
                has_tools = bool(tool_index)
                chunk = {
                    **base,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls" if has_tools else finish}],
                    "usage": {
                        "prompt_tokens": usage.get("input_tokens", 0),
                        "completion_tokens": usage.get("output_tokens", 0),
                        "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
                    },
                }
                yield (f"data: {_json.dumps(chunk)}\n\n").encode()
                yield b"data: [DONE]\n\n"
                break


async def chat_via_responses(
    client: httpx.AsyncClient,
    entry: AccountEntry,
    payload: dict,
) -> dict:
    """通过 Copilot /responses 端点非流式请求，返回 Chat Completions 格式 dict。"""
    model = payload.get("model", "")
    rp = {**_build_responses_payload(payload), "stream": False}
    url = f"{_copilot_base_url(entry.account_type)}/responses"
    headers = {**_copilot_headers(entry), "X-Initiator": "user"}

    resp = await client.post(url, headers=headers, json=rp)
    if resp.status_code >= 400:
        logger.error("Copilot /responses %d model=%s: %s", resp.status_code, model, resp.text[:500])
        if resp.status_code == 403:
            import asyncio
            asyncio.create_task(mark_no_license(entry.account_id))
    resp.raise_for_status()
    data = resp.json()

    text = ""
    tool_calls = []
    for item in data.get("output", []):
        itype = item.get("type")
        if itype == "message":
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    text += part.get("text", "")
        elif itype == "function_call":
            tool_calls.append({
                "id": item.get("call_id", ""),
                "type": "function",
                "function": {"name": item.get("name", ""), "arguments": item.get("arguments", "")},
            })

    usage = data.get("usage", {})
    message: dict = {"role": "assistant", "content": text or None}
    if tool_calls:
        message["tool_calls"] = tool_calls

    return {
        "id": data.get("id", f"chatcmpl-{uuid.uuid4().hex[:12]}"),
        "object": "chat.completion",
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if tool_calls else "stop"}],
        "usage": {
            "prompt_tokens": usage.get("input_tokens", 0),
            "completion_tokens": usage.get("output_tokens", 0),
            "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
        },
    }


async def stream_chat_completions(
    client: httpx.AsyncClient,
    entry: AccountEntry,
    payload: dict,
) -> AsyncIterator[bytes]:
    """流式转发，使用 aiter_lines() 确保每次 yield 一个完整的 SSE 行（含 \\n\\n）。"""
    vision = _has_vision(payload)
    is_agent = _is_agent_call(payload)
    headers = {
        **_copilot_headers(entry, vision),
        "X-Initiator": "agent" if is_agent else "user",
    }
    url = f"{_copilot_base_url(entry.account_type)}/chat/completions"

    async with client.stream("POST", url, headers=headers, json=payload) as resp:
        if resp.status_code >= 400:
            body = await resp.aread()
            logger.error("Copilot API %d for model=%s: %s", resp.status_code, payload.get("model"), body.decode(errors="ignore")[:500])
            if resp.status_code == 403:
                import asyncio
                asyncio.create_task(mark_no_license(entry.account_id))
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            stripped = line.strip()
            if stripped:           # 跳过空行（SSE 事件分隔符）
                yield (stripped + "\n\n").encode()


async def chat_completions(
    client: httpx.AsyncClient,
    entry: AccountEntry,
    payload: dict,
) -> dict:
    """非流式请求，直接返回 JSON。"""
    vision = _has_vision(payload)
    is_agent = _is_agent_call(payload)
    headers = {
        **_copilot_headers(entry, vision),
        "X-Initiator": "agent" if is_agent else "user",
    }
    url = f"{_copilot_base_url(entry.account_type)}/chat/completions"
    resp = await client.post(url, headers=headers, json=payload)
    resp.raise_for_status()
    return resp.json()


async def get_models(client: httpx.AsyncClient, entry: AccountEntry) -> dict:
    url = f"{_copilot_base_url(entry.account_type)}/models"
    resp = await client.get(url, headers=_copilot_headers(entry))
    resp.raise_for_status()
    return resp.json()


async def create_embeddings(
    client: httpx.AsyncClient,
    entry: AccountEntry,
    payload: dict,
) -> dict:
    url = f"{_copilot_base_url(entry.account_type)}/embeddings"
    resp = await client.post(url, headers=_copilot_headers(entry), json=payload)
    resp.raise_for_status()
    return resp.json()

