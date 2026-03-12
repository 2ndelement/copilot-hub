"""备份管理路由（管理员专用）。"""
import hashlib
import os
import time
from typing import Optional

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import DB_PATH
from routers.deps import require_admin, SessionContext
from services import backup_manager

router = APIRouter(prefix="/admin/backups", tags=["backup"])


class BackupConfigRequest(BaseModel):
    enabled: Optional[bool] = None
    interval_hours: Optional[float] = None
    max_count: Optional[int] = None
    backup_dir: Optional[str] = None


class CreateBackupRequest(BaseModel):
    note: str = ""


# ── 配置 ──────────────────────────────────────────────────────────────────────

@router.get("/config")
async def get_config(_: str = Depends(require_admin)):
    return await backup_manager.get_backup_config()


@router.patch("/config")
async def update_config(body: BackupConfigRequest, _: str = Depends(require_admin)):
    await backup_manager.save_backup_config(
        enabled=body.enabled,
        interval_hours=body.interval_hours,
        max_count=body.max_count,
        backup_dir=body.backup_dir,
    )
    return await backup_manager.get_backup_config()


# ── 列表 ──────────────────────────────────────────────────────────────────────

@router.get("")
async def list_backups(_: str = Depends(require_admin)):
    backups = await backup_manager.list_backups()
    return {"backups": backups, "total": len(backups)}


# ── 创建（手动）──────────────────────────────────────────────────────────────

@router.post("")
async def create_backup(body: CreateBackupRequest, _: str = Depends(require_admin)):
    result = await backup_manager.create_backup(trigger="manual", note=body.note)
    return result


# ── 删除 ──────────────────────────────────────────────────────────────────────

@router.delete("/{backup_id}")
async def delete_backup(backup_id: int, _: str = Depends(require_admin)):
    ok = await backup_manager.delete_backup(backup_id)
    if not ok:
        raise HTTPException(404, "备份不存在")
    return {"ok": True}


# ── 恢复 ──────────────────────────────────────────────────────────────────────

@router.post("/{backup_id}/restore")
async def restore_backup(backup_id: int, _: str = Depends(require_admin)):
    try:
        result = await backup_manager.restore_backup(backup_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    except FileNotFoundError as e:
        raise HTTPException(410, str(e))
    return result


# ── 下载 ──────────────────────────────────────────────────────────────────────

@router.get("/{backup_id}/download")
async def download_backup(
    backup_id: int,
    request: Request,
    token: Optional[str] = Query(None),  # allow ?token= for window.open
):
    # Accept token from header OR query param (for browser download)
    raw_token = token or request.headers.get("X-Session-Token")
    if not raw_token:
        raise HTTPException(401, "未登录")
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT u.is_admin FROM user_sessions s JOIN users u ON u.id=s.user_id"
            " WHERE s.token_hash=? AND s.expires_at>?", (token_hash, now)
        ) as cur:
            row = await cur.fetchone()
    if not row or not row[0]:
        raise HTTPException(403, "需要管理员权限")

    path = await backup_manager.get_backup_file_path(backup_id)
    if not path:
        raise HTTPException(404, "备份文件不存在")
    filename = os.path.basename(path)
    return FileResponse(
        path=path,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
