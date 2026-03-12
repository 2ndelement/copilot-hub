"""管理员专用路由。"""
import aiosqlite
import bcrypt
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from routers.deps import SessionContext, db_dep, require_admin

router = APIRouter(prefix="/admin", tags=["admin"])


class UpdateUserRequest(BaseModel):
    username: Optional[str] = None
    display_name: Optional[str] = None
    password: Optional[str] = None


def _hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()


@router.get("/users")
async def list_users(
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute(
        """SELECT u.id, u.username, u.display_name, u.is_admin, u.created_at,
                  (SELECT COUNT(*) FROM api_keys ak WHERE ak.user_id=u.id AND ak.is_active=1) AS key_count,
                  (SELECT COUNT(*) FROM github_accounts ga WHERE ga.owner_user_id=u.id) AS account_count
             FROM users u ORDER BY u.created_at"""
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    if user_id == sess.user_id:
        raise HTTPException(400, "不能删除自己")
    await db.execute("DELETE FROM users WHERE id=?", (user_id,))
    await db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/toggle-admin")
async def toggle_admin(
    user_id: int,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    if user_id == sess.user_id:
        raise HTTPException(400, "不能修改自己的管理员权限")
    async with db.execute("SELECT is_admin FROM users WHERE id=?", (user_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "用户不存在")
    new_val = 0 if row["is_admin"] else 1
    await db.execute("UPDATE users SET is_admin=? WHERE id=?", (new_val, user_id))
    await db.commit()
    return {"is_admin": bool(new_val)}


@router.get("/keys")
async def list_all_keys(
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute(
        """SELECT ak.id, ak.key_prefix, ak.name, ak.is_active,
                  ak.expires_at, ak.last_used_at, ak.created_at,
                  ak.model_scope, u.username
             FROM api_keys ak JOIN users u ON u.id = ak.user_id
            ORDER BY ak.created_at DESC"""
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


class KeyScopeUpdate(BaseModel):
    scope: str  # 'default' or 'all'


@router.patch("/keys/{key_id}/scope")
async def set_key_scope(
    key_id: int,
    body: KeyScopeUpdate,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    if body.scope not in ("default", "all"):
        raise HTTPException(400, "scope must be 'default' or 'all'")
    async with db.execute("SELECT key_hash FROM api_keys WHERE id=?", (key_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Key not found")
    await db.execute("UPDATE api_keys SET model_scope=? WHERE id=?", (body.scope, key_id))
    await db.commit()
    # Invalidate cache so new scope takes effect immediately
    from routers.deps import invalidate_api_key_cache
    invalidate_api_key_cache(row["key_hash"])
    return {"id": key_id, "model_scope": body.scope}


@router.get("/accounts")
async def list_all_accounts(
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute(
        """SELECT ga.id AS account_id, ga.github_login, ga.account_type,
                  ga.status, ga.created_at,
                  u.username AS owner_username,
                  u.display_name AS owner_display_name
             FROM github_accounts ga
             LEFT JOIN users u ON u.id = ga.owner_user_id
            ORDER BY ga.created_at DESC"""
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.patch("/users/{user_id}")
async def update_user(
    user_id: int,
    req: UpdateUserRequest,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute("SELECT id FROM users WHERE id=?", (user_id,)) as cur:
        if not await cur.fetchone():
            raise HTTPException(404, "用户不存在")

    if req.username:
        async with db.execute("SELECT id FROM users WHERE username=? AND id!=?", (req.username.strip(), user_id)) as cur:
            if await cur.fetchone():
                raise HTTPException(400, "用户名已存在")
        await db.execute("UPDATE users SET username=? WHERE id=?", (req.username.strip(), user_id))

    if req.display_name is not None:
        await db.execute("UPDATE users SET display_name=? WHERE id=?", (req.display_name.strip(), user_id))

    if req.password:
        new_hash = _hash_password(req.password)
        await db.execute("UPDATE users SET password_hash=? WHERE id=?", (new_hash, user_id))

    await db.commit()
    return {"ok": True}


@router.delete("/keys/{key_id}")
async def admin_delete_key(
    key_id: int,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute("SELECT id FROM api_keys WHERE id=?", (key_id,)) as cur:
        if not await cur.fetchone():
            raise HTTPException(404, "Key 不存在")
    await db.execute("DELETE FROM api_keys WHERE id=?", (key_id,))
    await db.commit()
    return {"ok": True}


@router.delete("/accounts/{account_id}")
async def admin_delete_account(
    account_id: int,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    from services import token_manager
    from routers.dashboard import _usage_cache
    async with db.execute("SELECT id FROM github_accounts WHERE id=?", (account_id,)) as cur:
        if not await cur.fetchone():
            raise HTTPException(404, "账号不存在")
    # 只清理会话状态，用量历史保留（github_account_id 变 NULL，github_login 快照保留）
    await db.execute("DELETE FROM session_affinity WHERE github_account_id=?", (account_id,))
    await db.execute("DELETE FROM github_accounts WHERE id=?", (account_id,))
    await db.commit()
    await token_manager.remove_account(account_id)
    _usage_cache["ts"] = 0.0
    return {"ok": True}



# ── 系统配置 ─────────────────────────────────────────────────────────────────

class SystemSettings(BaseModel):
    https_proxy: str = ""           # 空字符串 = 不使用代理
    allow_registration: bool = True  # 是否开放注册


@router.get("/settings")
async def get_settings(
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """获取系统配置。"""
    async with db.execute("SELECT key, value FROM settings") as cur:
        rows = await cur.fetchall()
    kv = {r[0]: r[1] for r in rows}
    import config as _cfg
    return SystemSettings(
        https_proxy=kv.get("https_proxy", _cfg.HTTPS_PROXY),
        allow_registration=kv.get("allow_registration", "1") != "0",
    )


@router.put("/settings")
async def update_settings(
    body: SystemSettings,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """更新系统配置，持久化到 DB 并立即热重载 HTTP 客户端。"""
    await db.execute(
        "INSERT INTO settings(key,value) VALUES('https_proxy',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (body.https_proxy.strip(),)
    )
    await db.execute(
        "INSERT INTO settings(key,value) VALUES('allow_registration',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        ("1" if body.allow_registration else "0",)
    )
    await db.commit()
    import config as _cfg
    import httpx as _httpx
    from services import token_manager as _tm
    from routers.proxy import set_http_client as _set_client
    new_proxy = body.https_proxy.strip()
    _cfg.HTTPS_PROXY = new_proxy
    new_client = _httpx.AsyncClient(
        timeout=120.0, follow_redirects=True,
        proxy=new_proxy or None,
    )
    await _tm.reload_client(new_client)
    _set_client(new_client)
    return {"ok": True, "message": "配置已保存。"}


class CreateUserRequest(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None
    is_admin: bool = False


@router.post("/users")
async def admin_create_user(
    req: CreateUserRequest,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """管理员直接创建用户。"""
    username = req.username.strip()
    if not username or len(username) < 2:
        raise HTTPException(400, "用户名至少2位")
    if not req.password or len(req.password) < 6:
        raise HTTPException(400, "密码至少6位")
    async with db.execute("SELECT id FROM users WHERE username=?", (username,)) as cur:
        if await cur.fetchone():
            raise HTTPException(409, "用户名已存在")
    pw_hash = _hash_password(req.password)
    cursor = await db.execute(
        "INSERT INTO users (username, password_hash, display_name, is_admin) VALUES (?,?,?,?)",
        (username, pw_hash, req.display_name or username, 1 if req.is_admin else 0),
    )
    await db.commit()
    return {"ok": True, "user_id": cursor.lastrowid, "username": username}


@router.post("/restart")
async def restart_service(
    sess: SessionContext = Depends(require_admin),
):
    """重启 systemd 用户 service（copilot-hub）。"""
    import subprocess as _sub
    try:
        result = _sub.run(
            ["systemctl", "--user", "restart", "copilot-hub"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            return {"ok": True, "message": "服务重启中..."}
        else:
            return {"ok": False, "message": result.stderr.strip() or "重启失败"}
    except FileNotFoundError:
        return {"ok": False, "message": "systemctl 不可用（非 systemd 环境）"}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


# ── 连通性测试 ─────────────────────────────────────────────────────────────────

import time as _time
import httpx as _httpx


@router.post("/settings/test-proxy")
async def test_proxy(
    url: str = "https://www.google.com",
    sess: SessionContext = Depends(require_admin),
):
    """通过当前代理配置测试目标地址连通性（默认 google.com）。管理员专用。"""
    import config as _cfg
    proxy_url = _cfg.HTTPS_PROXY or None
    t0 = _time.monotonic()
    try:
        async with _httpx.AsyncClient(
            proxy=proxy_url,
            timeout=10.0,
            follow_redirects=True,
        ) as client:
            resp = await client.get(url)
        latency_ms = int((_time.monotonic() - t0) * 1000)
        return {
            "ok": True,
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "proxy": proxy_url or "（直连）",
            "url": url,
        }
    except Exception as exc:
        latency_ms = int((_time.monotonic() - t0) * 1000)
        return {
            "ok": False,
            "error": str(exc),
            "latency_ms": latency_ms,
            "proxy": proxy_url or "（直连）",
            "url": url,
        }


@router.post("/accounts/{account_id}/test")
async def test_account(
    account_id: int,
    sess: SessionContext = Depends(require_admin),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """测试指定 Copilot 账号的 API 连通性（请求 /models 端点）。管理员专用。"""
    from services import token_manager, copilot_proxy
    import config as _cfg

    entry = token_manager.get_entry(account_id)
    if entry is None:
        # 账号不在内存池中（可能 inactive），尝试从 DB 临时构建
        from crypto import decrypt
        async with db.execute(
            "SELECT id, github_login, github_token_enc, account_type, status FROM github_accounts WHERE id=?",
            (account_id,)
        ) as cur:
            row = await cur.fetchone()
        if not row:
            raise HTTPException(404, "账号不存在")
        # row = (id, github_login, github_token_enc, account_type, status)
        try:
            github_token = decrypt(row[2])  # github_token_enc
        except Exception:
            raise HTTPException(400, "Token 解密失败")

        from services.token_manager import AccountEntry
        from services.github_auth import get_copilot_token
        proxy_url = _cfg.HTTPS_PROXY or None
        async with _httpx.AsyncClient(proxy=proxy_url, timeout=15.0, follow_redirects=True) as client:
            t0 = _time.monotonic()
            try:
                ct_resp = await get_copilot_token(client, github_token)
                tmp = AccountEntry(
                    account_id=account_id,
                    github_login=row[1],
                    github_token=github_token,
                    account_type=row[3],
                    copilot_token=ct_resp.get("token"),
                )
                models = await copilot_proxy.get_models(client, tmp)
                latency_ms = int((_time.monotonic() - t0) * 1000)
                return {"ok": True, "model_count": len(models.get("data", [])), "latency_ms": latency_ms, "note": "不在活跃池中，已临时获取 token 测试"}
            except Exception as exc:
                latency_ms = int((_time.monotonic() - t0) * 1000)
                return {"ok": False, "error": str(exc), "latency_ms": latency_ms}
    else:
        # 账号在内存池，直接用现有 token
        proxy_url = _cfg.HTTPS_PROXY or None
        async with _httpx.AsyncClient(proxy=proxy_url, timeout=15.0, follow_redirects=True) as client:
            t0 = _time.monotonic()
            try:
                models = await copilot_proxy.get_models(client, entry)
                latency_ms = int((_time.monotonic() - t0) * 1000)
                return {"ok": True, "model_count": len(models.get("data", [])), "latency_ms": latency_ms}
            except _httpx.HTTPStatusError as exc:
                latency_ms = int((_time.monotonic() - t0) * 1000)
                return {"ok": False, "error": f"HTTP {exc.response.status_code}", "latency_ms": latency_ms}
            except Exception as exc:
                latency_ms = int((_time.monotonic() - t0) * 1000)
                return {"ok": False, "error": str(exc), "latency_ms": latency_ms}


# ── 系统日志（SSE 流式） ─────────────────────────────────────────────────────

import subprocess as _sub
import asyncio as _asyncio
import datetime as _dt
import json as _json
import hashlib as _hashlib

# 屏蔽词：日志流中过滤掉对日志接口本身的访问记录
_LOG_FILTER_PATTERNS = ("/admin/logs",)

_PRIORITY_MAP = {
    0: "CRITICAL", 1: "CRITICAL", 2: "CRITICAL",
    3: "ERROR", 4: "WARNING", 5: "INFO", 6: "INFO", 7: "DEBUG",
}

_REL_MAP = {
    "30min": _dt.timedelta(minutes=30),
    "1h":    _dt.timedelta(hours=1),
    "6h":    _dt.timedelta(hours=6),
    "1d":    _dt.timedelta(days=1),
}


def _since_arg(since: str) -> str:
    """将相对时间简写转换为 journalctl --since 接受的本地时间字符串。"""
    delta = _REL_MAP.get(since)
    if delta:
        return (_dt.datetime.now() - delta).strftime("%Y-%m-%d %H:%M:%S")
    return since  # 已经是绝对时间字符串或空


def _parse_journal_line(raw: str, level_filter: str) -> dict | None:
    """解析一行 journald JSON 输出，返回 {ts, level, msg} 或 None（跳过）。"""
    raw = raw.strip()
    if not raw:
        return None
    try:
        obj = _json.loads(raw)
    except Exception:
        return None
    msg = obj.get("MESSAGE", "")
    if not isinstance(msg, str):
        return None
    # 屏蔽日志面板自身的请求
    if any(p in msg for p in _LOG_FILTER_PATTERNS):
        return None
    priority = int(obj.get("PRIORITY", 6))
    lvl = _PRIORITY_MAP.get(priority, "INFO")
    if level_filter and lvl != level_filter.upper():
        return None
    ts_iso = ""
    ts_us = obj.get("__REALTIME_TIMESTAMP", "")
    if ts_us:
        ts_iso = _dt.datetime.fromtimestamp(
            int(ts_us) / 1_000_000, tz=_dt.timezone.utc
        ).isoformat()
    return {"ts": ts_iso, "level": lvl, "msg": msg}


async def _auth_token_query(token: str, db) -> bool:
    """通过 query param 校验 session token，返回 is_admin。"""
    if not token:
        return False
    token_hash = _hashlib.sha256(token.encode()).hexdigest()
    now = int(_dt.datetime.now().timestamp())
    async with db.execute(
        """SELECT u.is_admin FROM user_sessions s
             JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ?""",
        (token_hash, now),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return False
    return bool(row[0])


async def _log_sse_generator(since: str, level: str, lines: int):
    """async generator：先 tail 历史日志，再 -f 跟踪新日志，以 SSE 格式 yield bytes。"""
    sa = _since_arg(since) if since else ""

    # ── 阶段 1：读取历史日志（journalctl -n）─────────────────────────────────
    hist_cmd = ["journalctl", "--user", "-u", "copilot-hub",
                "-n", str(min(lines, 2000)), "--no-pager", "--output=json"]
    if sa:
        hist_cmd += ["--since", sa]
    try:
        hist = _sub.run(hist_cmd, capture_output=True, text=True, timeout=10)
        for raw in hist.stdout.splitlines():
            entry = _parse_journal_line(raw, level)
            if entry:
                yield f"data: {_json.dumps(entry, ensure_ascii=False)}\n\n".encode()
    except Exception as exc:
        yield f"data: {_json.dumps({'error': str(exc)})}\n\n".encode()
        return

    # 通知前端历史已加载完毕
    yield b"data: {\"type\":\"history_end\"}\n\n"

    # ── 阶段 2：跟踪新日志（journalctl -f）───────────────────────────────────
    follow_cmd = ["journalctl", "--user", "-u", "copilot-hub",
                  "-f", "--no-pager", "--output=json"]
    try:
        proc = await _asyncio.create_subprocess_exec(
            *follow_cmd,
            stdout=_asyncio.subprocess.PIPE,
            stderr=_asyncio.subprocess.DEVNULL,
        )
        HEARTBEAT = 15.0  # seconds
        try:
            while True:
                try:
                    raw_b = await _asyncio.wait_for(
                        proc.stdout.readline(), timeout=HEARTBEAT
                    )
                except _asyncio.TimeoutError:
                    # 发送心跳保持连接
                    yield b": heartbeat\n\n"
                    continue
                if not raw_b:
                    break
                entry = _parse_journal_line(raw_b.decode(errors="ignore"), level)
                if entry:
                    yield f"data: {_json.dumps(entry, ensure_ascii=False)}\n\n".encode()
        except GeneratorExit:
            pass
        finally:
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
    except FileNotFoundError:
        yield b"data: {\"error\": \"journalctl not available\"}\n\n"


@router.get("/logs/stream")
async def stream_logs(
    token: str = "",      # session token via query param（EventSource 不支持自定义 header）
    since: str = "30min",
    level: str = "",
    lines: int = 200,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """SSE 流式日志，先推送历史再实时追踪。管理员专用（token query param 鉴权）。"""
    is_admin = await _auth_token_query(token, db)
    if not is_admin:
        from fastapi.responses import Response
        return Response(
            content='data: {"error":"未登录或无权限"}\n\n',
            media_type="text/event-stream",
            status_code=401,
        )
    from fastapi.responses import StreamingResponse as _SR
    return _SR(
        _log_sse_generator(since, level, lines),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )

