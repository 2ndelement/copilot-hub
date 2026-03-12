"""GitHub OAuth Device Flow 相关 API 封装。

全部移植自 ericc-ch/copilot-api，Python async 版本。
"""
import asyncio
import time
from typing import TypedDict

import httpx

from config import (
    API_VERSION,
    COPILOT_VERSION,
    GITHUB_CLIENT_ID,
    GITHUB_SCOPES,
    VSCODE_VERSION,
)

# ── 常量 ─────────────────────────────────────────────────────────────────────

_EDITOR_PLUGIN_VERSION = f"copilot-chat/{COPILOT_VERSION}"
_USER_AGENT = f"GitHubCopilotChat/{COPILOT_VERSION}"

_STANDARD_HEADERS = {
    "content-type": "application/json",
    "accept": "application/json",
}

_GITHUB_HEADERS_BASE = {
    **_STANDARD_HEADERS,
    "editor-version": f"vscode/{VSCODE_VERSION}",
    "editor-plugin-version": _EDITOR_PLUGIN_VERSION,
    "user-agent": _USER_AGENT,
    "x-github-api-version": API_VERSION,
    "x-vscode-user-agent-library-version": "electron-fetch",
}


def github_headers(github_token: str) -> dict:
    return {
        **_GITHUB_HEADERS_BASE,
        "authorization": f"token {github_token}",
    }


# ── 类型 ─────────────────────────────────────────────────────────────────────

class DeviceCodeResponse(TypedDict):
    device_code: str
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


class CopilotTokenResponse(TypedDict):
    token: str
    expires_at: int
    refresh_in: int


class CopilotUsageQuota(TypedDict):
    entitlement: int
    overage_count: int
    overage_permitted: bool
    percent_remaining: float
    quota_id: str
    quota_remaining: int
    remaining: int
    unlimited: bool


class CopilotUsageResponse(TypedDict):
    copilot_plan: str
    quota_reset_date: str
    quota_snapshots: dict  # chat / completions / premium_interactions


# ── Device Flow ───────────────────────────────────────────────────────────────

async def get_device_code(client: httpx.AsyncClient) -> DeviceCodeResponse:
    resp = await client.post(
        "https://github.com/login/device/code",
        headers=_STANDARD_HEADERS,
        json={"client_id": GITHUB_CLIENT_ID, "scope": GITHUB_SCOPES},
    )
    resp.raise_for_status()
    return resp.json()


async def poll_access_token(
    client: httpx.AsyncClient,
    device_code: str,
    interval: int,
) -> str:
    """轮询直到用户完成授权，返回 github access_token。
    
    对瞬时网络错误进行重试，不因单次失败而终止整个轮询。
    """
    sleep_sec = interval + 1
    consecutive_errors = 0
    max_consecutive_errors = 5  # 连续失败 5 次才真正放弃

    while True:
        await asyncio.sleep(sleep_sec)
        try:
            resp = await client.post(
                "https://github.com/login/oauth/access_token",
                headers=_STANDARD_HEADERS,
                json={
                    "client_id": GITHUB_CLIENT_ID,
                    "device_code": device_code,
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                },
            )
            consecutive_errors = 0  # reset on any response
            if not resp.is_success:
                continue
            data = resp.json()
            token = data.get("access_token")
            if token:
                return token
            # error codes from GitHub: authorization_pending, slow_down, etc.
            error = data.get("error", "")
            if error == "slow_down":
                sleep_sec = min(sleep_sec + 5, 30)
            elif error in ("expired_token", "access_denied"):
                raise RuntimeError(f"GitHub authorization failed: {error}")
        except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
            consecutive_errors += 1
            if consecutive_errors >= max_consecutive_errors:
                raise RuntimeError(f"GitHub 授权轮询连续失败 {max_consecutive_errors} 次: {exc}") from exc
            # transient error — wait a bit longer and retry
            sleep_sec = min(sleep_sec + 3, 30)


# ── Copilot Token 换取 ─────────────────────────────────────────────────────────

async def get_copilot_token(
    client: httpx.AsyncClient,
    github_token: str,
) -> CopilotTokenResponse:
    resp = await client.get(
        "https://api.github.com/copilot_internal/v2/token",
        headers=github_headers(github_token),
    )
    resp.raise_for_status()
    return resp.json()


# ── 用量查询（真实官方数据）────────────────────────────────────────────────────

async def get_copilot_usage(
    client: httpx.AsyncClient,
    github_token: str,
) -> CopilotUsageResponse:
    resp = await client.get(
        "https://api.github.com/copilot_internal/user",
        headers=github_headers(github_token),
    )
    resp.raise_for_status()
    return resp.json()


# ── GitHub 用户信息 ────────────────────────────────────────────────────────────

async def get_github_user(client: httpx.AsyncClient, github_token: str) -> dict:
    resp = await client.get(
        "https://api.github.com/user",
        headers={"authorization": f"token {github_token}", **_STANDARD_HEADERS},
    )
    resp.raise_for_status()
    return resp.json()
