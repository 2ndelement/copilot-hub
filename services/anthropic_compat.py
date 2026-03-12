"""Anthropic Messages API ↔ OpenAI Chat Completions 格式互转。

覆盖功能：
- 文本对话（含 system prompt）
- 图像内容
- Tools / tool_choice（自定义工具）
- tool_use / tool_result 消息轮次
- 流式响应（text + tool_use blocks）
"""
import json
import re
import uuid
from typing import Any


# ── 模型名规范化 ───────────────────────────────────────────────────────────────

# 旧版 claude-3.x 命名约定（版本号在家族名之前）→ Copilot 内部名
_LEGACY_MODEL_MAP: dict[str, str] = {
    "claude-3-5-sonnet":  "claude-sonnet-4.5",
    "claude-3-5-haiku":   "claude-haiku-4.5",
    "claude-3-opus":      "claude-opus-4.5",
    "claude-3-sonnet":    "claude-sonnet-4.5",
    "claude-3-haiku":     "claude-haiku-4.5",
    "claude-2":           "claude-sonnet-4.5",
    # 单版本号别名（无 minor 版本）
    "claude-opus-4":      "claude-opus-4.6",
    "claude-sonnet-4":    "claude-sonnet-4",
    "claude-haiku-4":     "claude-haiku-4.5",
}

def _normalize_model_name(model: str) -> str:
    """将 Anthropic 官方格式模型名自动转换为 GitHub Copilot 内部格式。

    规则：
    1. 已含 "." → Copilot 格式，直接返回
    2. 去除末尾日期后缀 (-YYYYMMDD)
    3. 查旧版静态映射表（claude-3.x 等）
    4. 通用转换：claude-{family}-{N}-{M}[-qualifier] → claude-{family}-{N}.{M}[-qualifier]
    5. 无法匹配 → 原样返回
    """
    # 已是 Copilot 格式（版本号含 "."，如 claude-sonnet-4.5）
    if "." in model:
        return model

    # 去掉末尾 8 位日期后缀
    base = re.sub(r"-\d{8}$", "", model)

    # 旧版静态映射
    if base in _LEGACY_MODEL_MAP:
        return _LEGACY_MODEL_MAP[base]

    # 通用转换：claude-{family}-{MAJOR}-{MINOR}[-qualifiers]
    # family 只含小写字母（如 sonnet / haiku / opus）
    m = re.match(r"^(claude-[a-z]+-)(\d+)-(\d+)((?:-[a-z]+)*)$", base)
    if m:
        prefix, major, minor, suffix = m.groups()
        return f"{prefix}{major}.{minor}{suffix}"

    # 无匹配（如 gpt-4o、claude-opus-4 单版本等），原样返回
    return model


# ── Anthropic → OpenAI ────────────────────────────────────────────────────────

def _convert_content_to_oai(content: Any, role: str) -> list[dict]:
    """将一条 Anthropic 消息的 content 展开为 0-N 条 OpenAI 消息。

    大多数情况返回 1 条；tool_result 可能返回多条 role=tool 消息。
    """
    if isinstance(content, str):
        return [{"role": role, "content": content}]

    # content 是 block 列表
    text_parts: list[dict] = []
    tool_use_blocks: list[dict] = []
    tool_result_blocks: list[dict] = []

    for block in content:
        btype = block.get("type")

        if btype == "text":
            text_parts.append({"type": "text", "text": block.get("text", "")})

        elif btype == "image":
            src = block.get("source", {})
            if src.get("type") == "base64":
                url = f"data:{src.get('media_type','image/jpeg')};base64,{src.get('data','')}"
            else:
                url = src.get("url", "")
            text_parts.append({"type": "image_url", "image_url": {"url": url}})

        elif btype == "tool_use":
            tool_use_blocks.append(block)

        elif btype == "tool_result":
            tool_result_blocks.append(block)

    messages = []

    # assistant 消息：text + tool_use → OpenAI assistant with tool_calls
    if role == "assistant":
        msg: dict[str, Any] = {"role": "assistant"}
        if text_parts:
            # 纯文本时用字符串，混合时用 list
            text_only = all(p.get("type") == "text" for p in text_parts)
            if text_only:
                msg["content"] = "".join(p["text"] for p in text_parts)
            else:
                msg["content"] = text_parts
        else:
            msg["content"] = None

        if tool_use_blocks:
            msg["tool_calls"] = [
                {
                    "id": b.get("id", f"toolu_{uuid.uuid4().hex[:12]}"),
                    "type": "function",
                    "function": {
                        "name": b.get("name", ""),
                        "arguments": json.dumps(b.get("input", {})),
                    },
                }
                for b in tool_use_blocks
            ]
        messages.append(msg)

    # user 消息：tool_result → 多条 role=tool 消息（OpenAI 格式要求单独一条）
    elif role == "user":
        if tool_result_blocks:
            for tr in tool_result_blocks:
                raw = tr.get("content", "")
                if isinstance(raw, list):
                    content_str = "".join(
                        b.get("text", "") for b in raw if b.get("type") == "text"
                    )
                else:
                    content_str = str(raw)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tr.get("tool_use_id", ""),
                    "content": content_str,
                })
        if text_parts or (not tool_result_blocks):
            # 有文本内容，或没有任何 tool_result（纯文本 user 消息）
            if text_parts:
                text_only = all(p.get("type") == "text" for p in text_parts)
                content_val = "".join(p["text"] for p in text_parts) if text_only else text_parts
                messages.append({"role": "user", "content": content_val})

    if not messages:
        messages.append({"role": role, "content": ""})

    return messages


def anthropic_to_openai(payload: dict) -> dict:
    """将 Anthropic Messages API 请求转换为 OpenAI Chat Completions 格式。"""
    messages: list[dict] = []

    # system prompt
    system = payload.get("system")
    if system:
        if isinstance(system, str):
            messages.append({"role": "system", "content": system})
        elif isinstance(system, list):
            text = " ".join(b.get("text", "") for b in system if b.get("type") == "text")
            messages.append({"role": "system", "content": text})

    # 逐条转换 messages
    for msg in payload.get("messages", []):
        role = msg.get("role", "user")
        messages.extend(_convert_content_to_oai(msg.get("content", ""), role))

    model = _normalize_model_name(payload.get("model", "claude-sonnet-4.5"))

    oai: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": payload.get("max_tokens", 4096),
        "stream": payload.get("stream", False),
    }

    if "temperature" in payload:
        oai["temperature"] = payload["temperature"]
    if "top_p" in payload:
        oai["top_p"] = payload["top_p"]
    if "stop_sequences" in payload:
        oai["stop"] = payload["stop_sequences"]

    # Tools 转换
    tools = payload.get("tools")
    if tools:
        oai["tools"] = _tools_anthropic_to_oai(tools)

    # tool_choice 转换
    tc = payload.get("tool_choice")
    if tc:
        tc_type = tc.get("type", "auto")
        if tc_type == "auto":
            oai["tool_choice"] = "auto"
        elif tc_type == "any":
            oai["tool_choice"] = "required"
        elif tc_type == "tool":
            oai["tool_choice"] = {"type": "function", "function": {"name": tc.get("name", "")}}

    return oai


def _tools_anthropic_to_oai(tools: list) -> list:
    result = []
    for t in tools:
        t_type = t.get("type", "custom")
        if t_type in ("custom", None, ""):
            result.append({
                "type": "function",
                "function": {
                    "name": t.get("name", ""),
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
                },
            })
        # 内置工具（computer_20241022 等）通常 Copilot 不支持，直接忽略
    return result


# ── OpenAI → Anthropic ────────────────────────────────────────────────────────

def openai_to_anthropic(oai_resp: dict, original_model: str) -> dict:
    """将 OpenAI Chat Completions 响应转换为 Anthropic Messages 格式。"""
    choice = (oai_resp.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    usage = oai_resp.get("usage") or {}

    stop_map = {
        "stop": "end_turn",
        "length": "max_tokens",
        "tool_calls": "tool_use",
        None: "end_turn",
    }
    stop_reason = stop_map.get(choice.get("finish_reason"), "end_turn")

    content: list[dict] = []

    # 文本内容
    text = msg.get("content")
    if text:
        content.append({"type": "text", "text": text})

    # 工具调用
    for tc in msg.get("tool_calls") or []:
        func = tc.get("function") or {}
        try:
            input_obj = json.loads(func.get("arguments", "{}"))
        except Exception:
            input_obj = {}
        content.append({
            "type": "tool_use",
            "id": tc.get("id", f"toolu_{uuid.uuid4().hex[:12]}"),
            "name": func.get("name", ""),
            "input": input_obj,
        })

    return {
        "id": "msg_" + uuid.uuid4().hex[:24],
        "type": "message",
        "role": "assistant",
        "model": original_model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
        },
    }


# ── OpenAI 请求 → Anthropic 请求 ─────────────────────────────────────────────

def openai_request_to_anthropic(oai_payload: dict) -> dict:
    """将 OpenAI Chat Completions 请求转换为 Anthropic Messages 请求格式。"""
    messages_in = oai_payload.get("messages", [])
    system_parts: list[str] = []
    messages_out: list[dict] = []

    for msg in messages_in:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role == "system":
            if isinstance(content, str):
                system_parts.append(content)
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        system_parts.append(part.get("text", ""))
            continue
        # tool_calls → tool_use content blocks
        if role == "assistant" and msg.get("tool_calls"):
            content_blocks: list[dict] = []
            if content:
                content_blocks.append({"type": "text", "text": content if isinstance(content, str) else str(content)})
            for tc in msg["tool_calls"]:
                func = tc.get("function") or {}
                try:
                    input_obj = json.loads(func.get("arguments", "{}"))
                except Exception:
                    input_obj = {}
                content_blocks.append({
                    "type": "tool_use",
                    "id": tc.get("id", f"toolu_{uuid.uuid4().hex[:12]}"),
                    "name": func.get("name", ""),
                    "input": input_obj,
                })
            messages_out.append({"role": "assistant", "content": content_blocks})
            continue
        # tool role → tool_result content block
        if role == "tool":
            messages_out.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": msg.get("tool_call_id", ""),
                    "content": content if isinstance(content, str) else str(content),
                }],
            })
            continue
        # normal user/assistant
        if isinstance(content, list):
            # multimodal content
            blocks: list[dict] = []
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    blocks.append({"type": "text", "text": part.get("text", "")})
                elif part.get("type") == "image_url":
                    url = (part.get("image_url") or {}).get("url", "")
                    if url.startswith("data:"):
                        media_type, b64 = url.split(";base64,", 1)
                        blocks.append({"type": "image", "source": {"type": "base64", "media_type": media_type[5:], "data": b64}})
                    else:
                        blocks.append({"type": "image", "source": {"type": "url", "url": url}})
            messages_out.append({"role": role, "content": blocks})
        else:
            messages_out.append({"role": role, "content": content})

    anthropic: dict[str, Any] = {
        "model": oai_payload.get("model", "claude-sonnet-4.5"),
        "messages": messages_out,
        "max_tokens": oai_payload.get("max_tokens") or 4096,
    }
    if system_parts:
        anthropic["system"] = "\n\n".join(system_parts)
    if "temperature" in oai_payload:
        anthropic["temperature"] = oai_payload["temperature"]
    if "top_p" in oai_payload:
        anthropic["top_p"] = oai_payload["top_p"]
    if oai_payload.get("stop"):
        anthropic["stop_sequences"] = oai_payload["stop"] if isinstance(oai_payload["stop"], list) else [oai_payload["stop"]]
    if oai_payload.get("stream"):
        anthropic["stream"] = True
    tools = oai_payload.get("tools")
    if tools:
        anthropic["tools"] = [
            {
                "name": t["function"]["name"],
                "description": t["function"].get("description", ""),
                "input_schema": t["function"].get("parameters", {"type": "object", "properties": {}}),
            }
            for t in tools if t.get("type") == "function"
        ]
    tc = oai_payload.get("tool_choice")
    if tc:
        if tc == "auto":
            anthropic["tool_choice"] = {"type": "auto"}
        elif tc == "required":
            anthropic["tool_choice"] = {"type": "any"}
        elif isinstance(tc, dict) and tc.get("type") == "function":
            anthropic["tool_choice"] = {"type": "tool", "name": tc["function"]["name"]}
    return anthropic


def anthropic_response_to_openai(anthropic_resp: dict, model: str) -> dict:
    """将 Anthropic Messages 响应转换为 OpenAI Chat Completions 格式。"""
    content_blocks = anthropic_resp.get("content") or []
    text_parts: list[str] = []
    tool_calls: list[dict] = []

    for i, block in enumerate(content_blocks):
        if block.get("type") == "text":
            text_parts.append(block.get("text", ""))
        elif block.get("type") == "tool_use":
            tool_calls.append({
                "id": block.get("id", f"call_{i}"),
                "type": "function",
                "function": {
                    "name": block.get("name", ""),
                    "arguments": json.dumps(block.get("input", {})),
                },
            })

    stop_map = {"end_turn": "stop", "max_tokens": "length", "tool_use": "tool_calls", "stop_sequence": "stop"}
    finish_reason = stop_map.get(anthropic_resp.get("stop_reason") or "end_turn", "stop")

    message: dict[str, Any] = {"role": "assistant", "content": "\n".join(text_parts) or None}
    if tool_calls:
        message["tool_calls"] = tool_calls
        if not message["content"]:
            message["content"] = None

    usage_in = anthropic_resp.get("usage") or {}
    pt = usage_in.get("input_tokens", 0)
    ct = usage_in.get("output_tokens", 0)

    return {
        "id": "chatcmpl-" + uuid.uuid4().hex[:24],
        "object": "chat.completion",
        "created": int(__import__("time").time()),
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
    }



class AnthropicStreamConverter:
    """将 OpenAI SSE 流逐行转换为 Anthropic SSE 事件字节串，维护内部状态。"""

    def __init__(self, original_model: str, msg_id: str):
        self.model = original_model
        self.msg_id = msg_id
        self._block_idx: int = -1          # 当前 content block 下标，-1=未开始
        self._in_text: bool = False         # 是否已开启文本块
        self._tool_blocks: dict[int, int] = {}  # oai tool_idx → anthropic block_idx
        self.last_usage: dict = {}
        self._message_delta_sent: bool = False  # 防止重复发送 message_delta

    def start_events(self) -> list[bytes]:
        """生成初始 message_start 事件。"""
        evt = {
            "type": "message_start",
            "message": {
                "id": self.msg_id, "type": "message", "role": "assistant",
                "model": self.model, "content": [], "stop_reason": None,
                "usage": {"input_tokens": 0, "output_tokens": 0},
            },
        }
        return [f"event: message_start\ndata: {json.dumps(evt)}\n\n".encode()]

    def convert_line(self, line: str) -> list[bytes]:
        """处理一行 SSE 数据，返回 0-N 条 Anthropic SSE 事件。"""
        if not line.startswith("data: "):
            return []
        data = line[6:].strip()
        if data == "[DONE]":
            events: list[bytes] = self._close_all_blocks()
            # Copilot 偶尔不发 finish_reason 直接 [DONE]，需确保 message_delta 在 message_stop 之前
            if not self._message_delta_sent:
                usage = self.last_usage
                md = {
                    "type": "message_delta",
                    "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                    "usage": {"output_tokens": usage.get("completion_tokens", 0)},
                }
                events.append(f"event: message_delta\ndata: {json.dumps(md)}\n\n".encode())
                self._message_delta_sent = True
            events.append(b"event: message_stop\ndata: {\"type\":\"message_stop\"}\n\n")
            return events
        try:
            obj = json.loads(data)
        except Exception:
            return []

        events: list[bytes] = []
        choice = (obj.get("choices") or [{}])[0]
        delta = choice.get("delta") or {}
        finish = choice.get("finish_reason")

        if obj.get("usage"):
            self.last_usage = obj["usage"]

        # ── 文本 delta ────────────────────────────────────────────────────────
        text = delta.get("content")
        if text:
            if not self._in_text:
                self._block_idx += 1
                cb = {"type": "content_block_start", "index": self._block_idx,
                      "content_block": {"type": "text", "text": ""}}
                events.append(f"event: content_block_start\ndata: {json.dumps(cb)}\n\n".encode())
                self._in_text = True
            delta_evt = {"type": "content_block_delta", "index": self._block_idx,
                         "delta": {"type": "text_delta", "text": text}}
            events.append(f"event: content_block_delta\ndata: {json.dumps(delta_evt)}\n\n".encode())

        # ── tool_calls delta ──────────────────────────────────────────────────
        for tc in delta.get("tool_calls") or []:
            tc_idx = tc.get("index", 0)
            if tc_idx not in self._tool_blocks:
                # 关闭文本块（如果有）
                if self._in_text:
                    events.extend(self._close_text_block())
                # 开启新 tool_use block
                self._block_idx += 1
                bidx = self._block_idx
                self._tool_blocks[tc_idx] = bidx
                func = tc.get("function") or {}
                cb = {
                    "type": "content_block_start", "index": bidx,
                    "content_block": {
                        "type": "tool_use",
                        "id": tc.get("id", f"toolu_{bidx:012d}"),
                        "name": func.get("name", ""),
                        "input": {},
                    },
                }
                events.append(f"event: content_block_start\ndata: {json.dumps(cb)}\n\n".encode())

            bidx = self._tool_blocks[tc_idx]
            func = tc.get("function") or {}
            args = func.get("arguments")
            if args:
                de = {"type": "content_block_delta", "index": bidx,
                      "delta": {"type": "input_json_delta", "partial_json": args}}
                events.append(f"event: content_block_delta\ndata: {json.dumps(de)}\n\n".encode())

        # ── finish ─────────────────────────────────────────────────────────────
        if finish and not self._message_delta_sent:
            events.extend(self._close_all_blocks())
            stop_map = {"stop": "end_turn", "length": "max_tokens", "tool_calls": "tool_use"}
            usage = obj.get("usage") or self.last_usage
            md = {
                "type": "message_delta",
                "delta": {"stop_reason": stop_map.get(finish, "end_turn"), "stop_sequence": None},
                "usage": {"output_tokens": usage.get("completion_tokens", 0)},
            }
            events.append(f"event: message_delta\ndata: {json.dumps(md)}\n\n".encode())
            self._message_delta_sent = True

        return events

    # ── private helpers ───────────────────────────────────────────────────────

    def _close_text_block(self) -> list[bytes]:
        if not self._in_text:
            return []
        self._in_text = False
        ev = {"type": "content_block_stop", "index": self._block_idx}
        return [f"event: content_block_stop\ndata: {json.dumps(ev)}\n\n".encode()]

    def _close_all_blocks(self) -> list[bytes]:
        events: list[bytes] = []
        if self._in_text:
            events.extend(self._close_text_block())
        for bidx in sorted(self._tool_blocks.values()):
            ev = {"type": "content_block_stop", "index": bidx}
            events.append(f"event: content_block_stop\ndata: {json.dumps(ev)}\n\n".encode())
        self._tool_blocks.clear()
        return events


# ── 保留旧函数签名（向后兼容）─────────────────────────────────────────────────

def openai_chunk_to_anthropic_events(chunk_line: str, original_model: str, msg_id: str) -> list[str]:
    """已废弃，仅供向后兼容。请使用 AnthropicStreamConverter。"""
    conv = AnthropicStreamConverter(original_model, msg_id)
    return [b.decode() for b in conv.convert_line(chunk_line)]
