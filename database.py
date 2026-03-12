"""SQLite 数据库初始化与连接管理（WAL 模式，aiosqlite）。"""
import aiosqlite

from config import DB_PATH

# ── DDL ─────────────────────────────────────────────────────────────────────

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

-- GitHub 账号（Copilot 资源提供方）
CREATE TABLE IF NOT EXISTS github_accounts (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id            INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- 谁添加的
    github_login             TEXT    UNIQUE NOT NULL,
    github_token_enc         TEXT    NOT NULL,
    copilot_token            TEXT,
    copilot_token_expires_at INTEGER,
    account_type             TEXT    NOT NULL DEFAULT 'individual',
    status                   TEXT    NOT NULL DEFAULT 'active',
    last_429_at              INTEGER,
    created_at               INTEGER NOT NULL DEFAULT (unixepoch())
);

-- 使用系统的终端用户
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    UNIQUE NOT NULL,
    password_hash TEXT,                               -- bcrypt hash; NULL = 未设密码（首次登录可设）
    is_admin      INTEGER NOT NULL DEFAULT 0,         -- 1 = 管理员
    display_name  TEXT,
    created_at    INTEGER NOT NULL DEFAULT (unixepoch())
);

-- 用户 Session Token（登录态）
CREATE TABLE IF NOT EXISTS user_sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT    UNIQUE NOT NULL,  -- sha256(raw_token), hex
    expires_at INTEGER NOT NULL,         -- unix timestamp
    created_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE INDEX IF NOT EXISTS idx_session_token ON user_sessions(token_hash);
CREATE INDEX IF NOT EXISTS idx_session_user  ON user_sessions(user_id);

-- API Keys（仅存 SHA-256 Hash，原始值只在生成时展示一次）
CREATE TABLE IF NOT EXISTS api_keys (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key_hash     TEXT    UNIQUE NOT NULL,   -- sha256(raw_key), hex
    key_prefix   TEXT    NOT NULL,          -- 前8字符，用于展示识别
    name         TEXT,
    is_active    INTEGER NOT NULL DEFAULT 1,
    expires_at   INTEGER,                   -- NULL = 永不过期
    last_used_at INTEGER,
    created_at   INTEGER NOT NULL DEFAULT (unixepoch())
);

-- 请求粒度用量记录
CREATE TABLE IF NOT EXISTS usage_records (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id        INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER NOT NULL REFERENCES github_accounts(id),
    model             TEXT,
    prompt_tokens     INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    endpoint          TEXT,
    status_code       INTEGER,
    latency_ms        INTEGER,
    created_at        INTEGER NOT NULL DEFAULT (unixepoch())
);

-- Session Affinity（api_key → github_account 的近期粘连映射）
CREATE TABLE IF NOT EXISTS session_affinity (
    api_key_id        INTEGER PRIMARY KEY REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER NOT NULL REFERENCES github_accounts(id),
    last_used_at      INTEGER NOT NULL,
    hit_count         INTEGER NOT NULL DEFAULT 1
);

-- 每日用量聚合（用于快速看板查询）
CREATE TABLE IF NOT EXISTS usage_daily (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id        INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER NOT NULL REFERENCES github_accounts(id),
    date              TEXT    NOT NULL,  -- YYYY-MM-DD (UTC)
    total_requests    INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    UNIQUE(api_key_id, github_account_id, date)
);

-- 系统配置 KV 表
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

-- ── 第三方 API 供应商 ─────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS ext_providers (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    name                    TEXT    NOT NULL,
    base_url                TEXT    NOT NULL,
    api_key_enc             TEXT    NOT NULL,
    provider_type           TEXT    NOT NULL DEFAULT 'openai_compat',
    quota_type              TEXT    NOT NULL DEFAULT 'none',
    quota_config            TEXT,
    quota_refresh_interval  INTEGER NOT NULL DEFAULT 300,
    status                  TEXT    NOT NULL DEFAULT 'active',
    notes                   TEXT,
    created_at              INTEGER NOT NULL DEFAULT (unixepoch())
);

-- 供应商提供的模型
CREATE TABLE IF NOT EXISTS ext_provider_models (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    provider_id     INTEGER NOT NULL REFERENCES ext_providers(id) ON DELETE CASCADE,
    model_id        TEXT    NOT NULL,
    model_alias     TEXT    NOT NULL,
    is_public       INTEGER NOT NULL DEFAULT 0,
    enabled         INTEGER NOT NULL DEFAULT 1,
    context_length  INTEGER,
    capabilities    TEXT    DEFAULT '["chat"]',
    notes           TEXT,
    last_tested_at  INTEGER,
    test_status     TEXT    DEFAULT 'unknown',
    test_error      TEXT,
    created_at      INTEGER NOT NULL DEFAULT (unixepoch()),
    UNIQUE(provider_id, model_id)
);

-- 供应商配额快照
CREATE TABLE IF NOT EXISTS ext_provider_quota (
    provider_id     INTEGER NOT NULL REFERENCES ext_providers(id) ON DELETE CASCADE,
    model_id        TEXT    NOT NULL DEFAULT '',
    quota_remaining INTEGER,
    quota_limit     INTEGER,
    quota_reset_at  INTEGER,
    refreshed_at    INTEGER NOT NULL DEFAULT (unixepoch()),
    PRIMARY KEY(provider_id, model_id)
);

-- 供应商侧 Session Affinity
CREATE TABLE IF NOT EXISTS ext_session_affinity (
    api_key_id      INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    model_alias     TEXT    NOT NULL,
    provider_id     INTEGER NOT NULL REFERENCES ext_providers(id) ON DELETE CASCADE,
    last_used_at    INTEGER NOT NULL,
    hit_count       INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY(api_key_id, model_alias)
);

-- 第三方用量记录
CREATE TABLE IF NOT EXISTS ext_usage_records (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id        INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    provider_id       INTEGER NOT NULL REFERENCES ext_providers(id) ON DELETE CASCADE,
    model_alias       TEXT,
    model_id          TEXT,
    prompt_tokens     INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    endpoint          TEXT,
    status_code       INTEGER,
    latency_ms        INTEGER,
    created_at        INTEGER NOT NULL DEFAULT (unixepoch())
);

-- 索引
CREATE INDEX IF NOT EXISTS idx_usage_apikey_time   ON usage_records(api_key_id, created_at);
CREATE INDEX IF NOT EXISTS idx_usage_account_time  ON usage_records(github_account_id, created_at);
CREATE INDEX IF NOT EXISTS idx_affinity_last_used  ON session_affinity(last_used_at);
CREATE INDEX IF NOT EXISTS idx_daily_date          ON usage_daily(date);
CREATE INDEX IF NOT EXISTS idx_apikey_user         ON api_keys(user_id);
CREATE INDEX IF NOT EXISTS idx_apikey_hash         ON api_keys(key_hash);
CREATE INDEX IF NOT EXISTS idx_ext_usage_key_time  ON ext_usage_records(api_key_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ext_usage_prov_time ON ext_usage_records(provider_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ext_model_alias     ON ext_provider_models(model_alias, enabled);

-- ── 数据库备份记录 ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS database_backups (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    filename    TEXT    NOT NULL UNIQUE,
    size_bytes  INTEGER NOT NULL DEFAULT 0,
    note        TEXT,                          -- 备注（手动备份时可填写）
    trigger     TEXT    NOT NULL DEFAULT 'manual',  -- manual / schedule / startup
    created_at  INTEGER NOT NULL DEFAULT (unixepoch())
);
"""


async def init_db() -> None:
    """建表（幂等，只用 CREATE TABLE IF NOT EXISTS，绝不删除现有数据），在应用启动时调用一次。"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(_SCHEMA)
        # 迁移：为已有表补充新列（ALTER TABLE IF NOT EXISTS 列不存在才加）
        migrations = [
            "ALTER TABLE users ADD COLUMN password_hash TEXT",
            "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE users ADD COLUMN display_name TEXT",
            "ALTER TABLE github_accounts ADD COLUMN owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL",
            "ALTER TABLE api_keys ADD COLUMN model_scope TEXT NOT NULL DEFAULT 'default'",
        ]
        for sql in migrations:
            try:
                await db.execute(sql)
            except Exception:
                pass  # 列已存在则忽略

        # 迁移1：为 usage_records/session_affinity/usage_daily 补 ON DELETE CASCADE（旧版本）
        await _migrate_cascade_fks(db)
        # 迁移2：usage_records/usage_daily 改为保留历史（SET NULL + github_login 快照列）
        await _migrate_usage_preserve_login(db)

        await db.commit()


async def _migrate_cascade_fks(db: aiosqlite.Connection) -> None:
    """为三张子表补全 ON DELETE CASCADE，保留现有数据。"""
    # 检查是否已迁移（通过查看 sqlite_master 的建表语句）
    async with db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='usage_records'"
    ) as cur:
        row = await cur.fetchone()
    if row and "ON DELETE CASCADE" in (row[0] or ""):
        return  # 已迁移，跳过

    # 关闭 FK 检查以便重建
    await db.executescript("""
PRAGMA foreign_keys=OFF;

-- 重建 usage_records
CREATE TABLE IF NOT EXISTS usage_records_new (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id        INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER NOT NULL REFERENCES github_accounts(id) ON DELETE CASCADE,
    model             TEXT,
    prompt_tokens     INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    endpoint          TEXT,
    status_code       INTEGER,
    latency_ms        INTEGER,
    created_at        INTEGER NOT NULL DEFAULT (unixepoch())
);
INSERT OR IGNORE INTO usage_records_new SELECT * FROM usage_records;
DROP TABLE usage_records;
ALTER TABLE usage_records_new RENAME TO usage_records;
CREATE INDEX IF NOT EXISTS idx_usage_apikey_time  ON usage_records(api_key_id, created_at);
CREATE INDEX IF NOT EXISTS idx_usage_account_time ON usage_records(github_account_id, created_at);

-- 重建 session_affinity
CREATE TABLE IF NOT EXISTS session_affinity_new (
    api_key_id        INTEGER PRIMARY KEY REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER NOT NULL REFERENCES github_accounts(id) ON DELETE CASCADE,
    last_used_at      INTEGER NOT NULL,
    hit_count         INTEGER NOT NULL DEFAULT 1
);
INSERT OR IGNORE INTO session_affinity_new SELECT * FROM session_affinity;
DROP TABLE session_affinity;
ALTER TABLE session_affinity_new RENAME TO session_affinity;
CREATE INDEX IF NOT EXISTS idx_affinity_last_used ON session_affinity(last_used_at);

-- 重建 usage_daily
CREATE TABLE IF NOT EXISTS usage_daily_new (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id        INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER NOT NULL REFERENCES github_accounts(id) ON DELETE CASCADE,
    date              TEXT    NOT NULL,
    total_requests    INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    UNIQUE(api_key_id, github_account_id, date)
);
INSERT OR IGNORE INTO usage_daily_new SELECT * FROM usage_daily;
DROP TABLE usage_daily;
ALTER TABLE usage_daily_new RENAME TO usage_daily;
CREATE INDEX IF NOT EXISTS idx_daily_date ON usage_daily(date);

PRAGMA foreign_keys=ON;
""")
    await db.commit()


async def _migrate_usage_preserve_login(db: aiosqlite.Connection) -> None:
    """将 usage_records/usage_daily 的 github_account_id 改为可空+SET NULL，
    并加 github_login TEXT 快照列，保留删除账号后的历史用量。"""
    async with db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='usage_records'"
    ) as cur:
        row = await cur.fetchone()
    sql = row[0] or "" if row else ""
    if "github_login" in sql:
        return  # 已迁移，跳过

    await db.executescript("""
PRAGMA foreign_keys=OFF;

-- 重建 usage_records：github_account_id 可空+SET NULL，加 github_login 快照
CREATE TABLE IF NOT EXISTS usage_records_v2 (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id        INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER REFERENCES github_accounts(id) ON DELETE SET NULL,
    github_login      TEXT,
    model             TEXT,
    prompt_tokens     INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    endpoint          TEXT,
    status_code       INTEGER,
    latency_ms        INTEGER,
    created_at        INTEGER NOT NULL DEFAULT (unixepoch())
);
INSERT INTO usage_records_v2
    (id, api_key_id, github_account_id, github_login, model,
     prompt_tokens, completion_tokens, total_tokens, endpoint, status_code, latency_ms, created_at)
SELECT ur.id, ur.api_key_id, ur.github_account_id,
       ga.github_login,
       ur.model, ur.prompt_tokens, ur.completion_tokens, ur.total_tokens,
       ur.endpoint, ur.status_code, ur.latency_ms, ur.created_at
FROM usage_records ur
LEFT JOIN github_accounts ga ON ga.id = ur.github_account_id;
DROP TABLE usage_records;
ALTER TABLE usage_records_v2 RENAME TO usage_records;
CREATE INDEX IF NOT EXISTS idx_usage_apikey_time  ON usage_records(api_key_id, created_at);
CREATE INDEX IF NOT EXISTS idx_usage_account_time ON usage_records(github_account_id, created_at);

-- 重建 usage_daily：同上
CREATE TABLE IF NOT EXISTS usage_daily_v2 (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id        INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    github_account_id INTEGER REFERENCES github_accounts(id) ON DELETE SET NULL,
    github_login      TEXT,
    date              TEXT    NOT NULL,
    total_requests    INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    UNIQUE(api_key_id, github_account_id, date)
);
INSERT INTO usage_daily_v2
    (id, api_key_id, github_account_id, github_login, date, total_requests, total_tokens)
SELECT ud.id, ud.api_key_id, ud.github_account_id,
       ga.github_login,
       ud.date, ud.total_requests, ud.total_tokens
FROM usage_daily ud
LEFT JOIN github_accounts ga ON ga.id = ud.github_account_id;
DROP TABLE usage_daily;
ALTER TABLE usage_daily_v2 RENAME TO usage_daily;
CREATE INDEX IF NOT EXISTS idx_daily_date ON usage_daily(date);

PRAGMA foreign_keys=ON;
""")
    await db.commit()


def get_db() -> aiosqlite.Connection:
    """返回一个异步上下文管理器，供路由依赖注入使用。"""
    return aiosqlite.connect(DB_PATH)
