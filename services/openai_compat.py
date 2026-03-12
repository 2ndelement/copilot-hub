"""OpenAI Chat Completions API 请求/响应规范化。

将客户端请求规范化为 Copilot API 接受的格式，
并将 Copilot 响应补全为完整的 OpenAI Chat Completions 格式。
"""
try:
    import orjson as _json_lib
    def _json_loads(s): return _json_lib.loads(s)
    def _json_dumps(obj): return _json_lib.dumps(obj, option=_json_lib.OPT_NON_STR_KEYS).decode()
except ImportError:
    import json as _json_lib
    def _json_loads(s): return _json_lib.loads(s)
    def _json_dumps(obj): return _json_lib.dumps(obj, ensure_ascii=False)
import json
import time
import uuid
from typing import Any


# ── 请求规范化 ────────────────────────────────────────────────────────────────

def normalize_request(payload: dict) -> dict:
    """规范化 OpenAI Chat Completions 请求以兼容 Copilot API。

    处理：
    - developer role → system role（GPT-4.1 新角色）
    - max_completion_tokens → max_tokens（Copilot 使用旧字段）
    - function role（已弃用） → tool role 兼容处理
    """
    out = dict(payload)

    # ① developer role → system (Copilot API 不识别 developer)
    messages = []
    for msg in out.get("messages", []):
        role = msg.get("role")
        if role == "developer":
            msg = {**msg, "role": "system"}
        messages.append(msg)
    out["messages"] = messages

    # ② max_completion_tokens → max_tokens（Copilot 只认 max_tokens）
    if "max_completion_tokens" in out:
        if "max_tokens" not in out:
            out["max_tokens"] = out["max_completion_tokens"]
        del out["max_completion_tokens"]

    # ③ response_format: json_schema → json_object（Copilot 可能不支持 json_schema）
    rf = out.get("response_format")
    if isinstance(rf, dict) and rf.get("type") == "json_schema":
        out["response_format"] = {"type": "json_object"}

    # ④ 移除 Copilot 不支持的字段（避免报错）
    for key in ("store", "metadata", "modalities", "prediction", "audio",
                "reasoning_effort", "service_tier", "logit_bias", "user"):
        out.pop(key, None)

    return out


# ── 响应规范化 ────────────────────────────────────────────────────────────────

_USAGE_DETAILS_DEFAULTS: dict[str, Any] = {
    "prompt_tokens_details": {"cached_tokens": 0, "audio_tokens": 0},
    "completion_tokens_details": {
        "reasoning_tokens": 0,
        "audio_tokens": 0,
        "accepted_prediction_tokens": 0,
        "rejected_prediction_tokens": 0,
    },
}


def normalize_response(resp: dict) -> dict:
    """将 Copilot 响应补全为完整的 OpenAI Chat Completions 格式。"""
    resp = dict(resp)

    # 顶层字段
    resp.setdefault("object", "chat.completion")
    resp.setdefault("created", int(time.time()))
    resp.setdefault("service_tier", "default")
    resp.setdefault("system_fingerprint", None)

    # choices 规范化
    choices = resp.get("choices") or []
    for choice in choices:
        msg = dict(choice.get("message") or {})
        msg.setdefault("refusal", None)
        msg.setdefault("annotations", [])
        choice["message"] = msg
        choice.setdefault("logprobs", None)

    resp["choices"] = choices

    # usage 规范化
    usage = dict(resp.get("usage") or {})
    pt = usage.get("prompt_tokens", 0)
    ct = usage.get("completion_tokens", 0)
    usage.setdefault("total_tokens", pt + ct)
    usage.setdefault("prompt_tokens_details", {"cached_tokens": 0, "audio_tokens": 0})
    usage.setdefault("completion_tokens_details", {
        "reasoning_tokens": 0, "audio_tokens": 0,
        "accepted_prediction_tokens": 0, "rejected_prediction_tokens": 0,
    })
    resp["usage"] = usage

    return resp


# ── 流式响应规范化 ─────────────────────────────────────────────────────────────

def normalize_stream_chunk(line: str) -> str:
    """将单行 SSE 数据规范化为完整 OpenAI 流式格式（仅处理 data: 行）。
    
    输入/输出均不含尾部换行符，调用方负责添加 \\n\\n。
    """
    normalized, _ = normalize_extract_chunk(line)
    return normalized


def normalize_extract_chunk(line: str, override_model: str | None = None) -> tuple:
    """规范化单行 SSE data 并同时提取 id/usage 元数据，只做一次 JSON 解析。

    返回 (normalized_line_str, meta_dict)，meta 可含 "id"、"usage"。
    输入/输出均不含尾部换行符，调用方负责添加 \\n\\n。

    override_model: 若提供，将 chunk 中的 model 字段替换为该值（确保日志和客户端
    看到的是归一化后的模型名，而非 Copilot 内部模型名）。
    """
    meta: dict = {}
    if not line.startswith("data: "):
        return line, meta
    data = line[6:].strip()
    if data == "[DONE]":
        return line, meta
    try:
        obj = _json_loads(data)
    except Exception:
        return line, meta

    # 提取元数据
    if obj.get("id"):
        meta["id"] = obj["id"]
    if obj.get("usage"):
        meta["usage"] = obj["usage"]

    # 用归一化模型名覆盖 Copilot 内部模型名
    if override_model and obj.get("model") is not None:
        obj["model"] = override_model

    # 确保 object 字段
    obj.setdefault("object", "chat.completion.chunk")
    obj.setdefault("system_fingerprint", None)

    # 规范化 choices delta
    for choice in obj.get("choices") or []:
        choice.setdefault("logprobs", None)
        delta = dict(choice.get("delta") or {})
        # 首个 delta 包含 role 时加 refusal: null
        if delta.get("role"):
            delta.setdefault("refusal", None)
        # 移除 Copilot 私有字段（避免客户端 JSON 解析错误）
        for k in ("reasoning_opaque", "content_filter_results",
                  "content_filter_offsets", "finish_details"):
            delta.pop(k, None)
            choice.pop(k, None)
        # Copilot 的 tool_calls index 与 content_block 编号一致（从 1 开始），
        # 而标准 OAI 要求 index 从 0 开始。重新编排为连续 0-based index。
        if delta.get("tool_calls"):
            seen: dict[int, int] = {}  # original_index → new_index
            new_tcs = []
            for tc in delta["tool_calls"]:
                orig = tc.get("index", 0)
                if orig not in seen:
                    seen[orig] = len(seen)
                new_tc = dict(tc)
                new_tc["index"] = seen[orig]
                new_tcs.append(new_tc)
            delta["tool_calls"] = new_tcs
        choice["delta"] = delta

    # 移除顶层私有字段
    for k in ("prompt_filter_results", "prompt_annotations"):
        obj.pop(k, None)

    return f"data: {_json_dumps(obj)}", meta


def make_usage_chunk(resp_id: str, model: str, usage: dict) -> bytes:
    """生成 stream_options.include_usage 要求的最终 usage chunk。"""
    chunk = {
        "id": resp_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "system_fingerprint": None,
        "choices": [],
        "usage": {
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "total_tokens": (usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)),
            "prompt_tokens_details": {"cached_tokens": 0, "audio_tokens": 0},
            "completion_tokens_details": {
                "reasoning_tokens": 0, "audio_tokens": 0,
                "accepted_prediction_tokens": 0, "rejected_prediction_tokens": 0,
            },
        },
    }
    return f"data: {_json_dumps(chunk)}\n\ndata: [DONE]\n\n".encode()
