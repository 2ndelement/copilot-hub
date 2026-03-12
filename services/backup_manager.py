"""Database backup manager.

Provides:
  - Periodic automatic backup loop (interval configurable via settings table)
  - Manual backup trigger
  - List / delete / restore backups
  - All backups stored in BACKUP_DIR as plain files (NO database tracking)

备份文件完全独立于数据库，不使用 database_backups 表。
备份元数据（触发类型、时间戳）从文件名 copilot_hub_{ts}_{trigger}.db 解析。
备注存储在同目录的 .meta 伴随文件中（如 copilot_hub_{ts}_{trigger}.meta）。
"""
import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Optional

import aiosqlite

from config import DB_PATH

logger = logging.getLogger(__name__)

# Default backup settings (overridable via DB settings table)
DEFAULT_INTERVAL_HOURS = 6      # 每6小时自动备份一次
DEFAULT_MAX_BACKUPS = 20        # 最多保留20份

BACKUP_DIR = str(Path(DB_PATH).parent / "backups")

# 备份文件名正则 copilot_hub_{ts}_{trigger}.db
_BACKUP_RE = re.compile(r"^copilot_hub_(\d+)_([a-z_]+)\.db$")


# ── 设置读写 ────────────────────────────────────────────────────────────────

async def _get_setting(db: aiosqlite.Connection, key: str, default: str = "") -> str:
    async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cur:
        row = await cur.fetchone()
    return row[0] if row else default


async def _set_setting(db: aiosqlite.Connection, key: str, value: str) -> None:
    await db.execute(
        "INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, value)
    )
    await db.commit()


async def get_backup_config() -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        enabled = await _get_setting(db, "backup_enabled", "1")
        interval = await _get_setting(db, "backup_interval_hours", str(DEFAULT_INTERVAL_HOURS))
        max_count = await _get_setting(db, "backup_max_count", str(DEFAULT_MAX_BACKUPS))
        backup_dir = await _get_setting(db, "backup_dir", BACKUP_DIR)
    return {
        "enabled": enabled == "1",
        "interval_hours": float(interval),
        "max_count": int(max_count),
        "backup_dir": backup_dir,
    }


async def save_backup_config(
    enabled: Optional[bool] = None,
    interval_hours: Optional[float] = None,
    max_count: Optional[int] = None,
    backup_dir: Optional[str] = None,
) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        if enabled is not None:
            await _set_setting(db, "backup_enabled", "1" if enabled else "0")
        if interval_hours is not None:
            await _set_setting(db, "backup_interval_hours", str(interval_hours))
        if max_count is not None:
            await _set_setting(db, "backup_max_count", str(max_count))
        if backup_dir is not None:
            await _set_setting(db, "backup_dir", backup_dir)


# ── 文件扫描工具 ──────────────────────────────────────────────────────────────

def _scan_backup_files(backup_dir: str) -> list[dict]:
    """扫描 backup_dir 目录，解析所有备份文件，返回按时间戳降序的列表。"""
    if not os.path.isdir(backup_dir):
        return []
    entries = []
    for fname in os.listdir(backup_dir):
        m = _BACKUP_RE.match(fname)
        if not m:
            continue
        ts = int(m.group(1))
        trigger = m.group(2)
        path = os.path.join(backup_dir, fname)
        size = os.path.getsize(path)
        # 读取伴随 .meta 文件中的备注
        meta_path = os.path.join(backup_dir, fname[:-3] + ".meta")
        note = ""
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as mf:
                    note = json.load(mf).get("note", "")
            except Exception:
                pass
        entries.append({
            "id": ts,           # 用时间戳作 ID（整数，唯一）
            "filename": fname,
            "size_bytes": size,
            "note": note,
            "trigger": trigger,
            "created_at": ts,
            "exists": True,     # 文件扫描到即存在
        })
    entries.sort(key=lambda x: x["created_at"], reverse=True)
    return entries


def _find_backup_by_id(backup_id: int, backup_dir: str) -> Optional[dict]:
    """按时间戳 ID 在 backup_dir 中查找备份条目，返回 None 表示不存在。"""
    for entry in _scan_backup_files(backup_dir):
        if entry["id"] == backup_id:
            return entry
    return None


# ── 备份核心操作 ──────────────────────────────────────────────────────────────

def _ensure_backup_dir(backup_dir: str) -> None:
    os.makedirs(backup_dir, exist_ok=True)


async def create_backup(
    trigger: str = "manual",
    note: str = "",
) -> dict:
    """创建一次数据库备份，返回备份文件信息。备份文件完全独立，不写入数据库。"""
    cfg = await get_backup_config()
    backup_dir = cfg["backup_dir"]
    _ensure_backup_dir(backup_dir)

    ts = int(time.time())
    filename = f"copilot_hub_{ts}_{trigger}.db"
    dest = os.path.join(backup_dir, filename)

    # SQLite hot-copy: flush WAL then copy
    await asyncio.to_thread(_copy_db, DB_PATH, dest)

    size = os.path.getsize(dest)

    # 若有备注，写入 .meta 伴随文件
    if note:
        meta_path = dest[:-3] + ".meta"
        try:
            with open(meta_path, "w", encoding="utf-8") as mf:
                json.dump({"note": note, "trigger": trigger, "created_at": ts}, mf)
        except Exception:
            pass

    logger.info("Backup created: %s (%d bytes)", filename, size)

    # 自动清理超出 max_count 的旧备份（仅操作文件）
    await _prune_backups(cfg["max_count"], backup_dir)

    return {"id": ts, "filename": filename, "size_bytes": size,
            "trigger": trigger, "note": note, "created_at": ts}


def _copy_db(src: str, dst: str) -> None:
    """线程安全的数据库文件拷贝（使用 sqlite3 备份 API）。"""
    import sqlite3
    src_conn = sqlite3.connect(src)
    dst_conn = sqlite3.connect(dst)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


async def _prune_backups(max_count: int, backup_dir: str) -> None:
    """删除最旧的备份文件直到总数 <= max_count。"""
    entries = _scan_backup_files(backup_dir)
    to_delete = entries[max_count:]  # entries 已按时间戳降序，超出的在末尾
    for entry in to_delete:
        _delete_backup_files(entry["filename"], backup_dir)
        logger.info("Pruned old backup: %s", entry["filename"])


def _delete_backup_files(filename: str, backup_dir: str) -> None:
    """删除备份 .db 文件及其 .meta 伴随文件。"""
    path = os.path.join(backup_dir, filename)
    if os.path.exists(path):
        os.remove(path)
    meta_path = os.path.join(backup_dir, filename[:-3] + ".meta")
    if os.path.exists(meta_path):
        os.remove(meta_path)


# ── 列表 / 删除 / 恢复 ────────────────────────────────────────────────────────

async def list_backups() -> list[dict]:
    """扫描备份目录，返回所有备份条目（完全文件驱动，不查数据库）。"""
    cfg = await get_backup_config()
    return _scan_backup_files(cfg["backup_dir"])


async def delete_backup(backup_id: int) -> bool:
    cfg = await get_backup_config()
    entry = _find_backup_by_id(backup_id, cfg["backup_dir"])
    if not entry:
        return False
    _delete_backup_files(entry["filename"], cfg["backup_dir"])
    logger.info("Deleted backup: %s", entry["filename"])
    return True


async def restore_backup(backup_id: int) -> dict:
    """从备份恢复数据库。恢复前自动创建当前库的备份（trigger=pre_restore）。"""
    cfg = await get_backup_config()
    backup_dir = cfg["backup_dir"]

    entry = _find_backup_by_id(backup_id, backup_dir)
    if not entry:
        raise ValueError(f"Backup {backup_id} not found")

    src = os.path.join(backup_dir, entry["filename"])
    if not os.path.exists(src):
        raise FileNotFoundError(f"Backup file missing: {entry['filename']}")

    # 先备份当前库
    pre_backup = await create_backup(
        trigger="pre_restore",
        note=f"恢复 {entry['filename']} 前的自动备份"
    )

    # 覆盖当前数据库
    await asyncio.to_thread(_copy_db, src, DB_PATH)
    logger.warning("Database restored from backup: %s", entry["filename"])

    return {"restored_from": entry["filename"], "pre_restore_backup": pre_backup["filename"]}


async def get_backup_file_path(backup_id: int) -> Optional[str]:
    cfg = await get_backup_config()
    entry = _find_backup_by_id(backup_id, cfg["backup_dir"])
    if not entry:
        return None
    path = os.path.join(cfg["backup_dir"], entry["filename"])
    return path if os.path.exists(path) else None


# ── 后台定时任务 ──────────────────────────────────────────────────────────────

async def _backup_loop() -> None:
    """定期自动备份后台循环（首次等待一个完整间隔再执行）。"""
    cfg = await get_backup_config()
    interval_sec = cfg["interval_hours"] * 3600
    await asyncio.sleep(interval_sec)  # 等待第一个间隔后再执行
    while True:
        try:
            cfg = await get_backup_config()
            interval_sec = cfg["interval_hours"] * 3600
            if cfg["enabled"]:
                await create_backup(trigger="schedule")
        except Exception as exc:
            logger.error("Scheduled backup failed: %s", exc)
        await asyncio.sleep(interval_sec)


def start_backup_loop() -> asyncio.Task:
    return asyncio.create_task(_backup_loop(), name="backup_loop")
