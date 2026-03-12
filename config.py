import os
import secrets

# ── 加密密钥（存储 github_token 时 AES-GCM 加密用），首次启动自动生成并持久化 ──
_KEY_FILE = os.path.join(os.path.dirname(__file__), ".secret_key")

def _load_or_create_key() -> bytes:
    if os.path.exists(_KEY_FILE):
        with open(_KEY_FILE, "rb") as f:
            return f.read()
    key = secrets.token_bytes(32)
    with open(_KEY_FILE, "wb") as f:
        f.write(key)
    os.chmod(_KEY_FILE, 0o600)
    return key

SECRET_KEY: bytes = _load_or_create_key()

# ── 数据库路径 ──
DB_PATH: str = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "copilot_hub.db"))

# ── 服务端口 ──
PORT: int = int(os.environ.get("PORT", "8000"))

# ── HTTP 代理（用于访问 Copilot API，空字符串 = 不使用代理）──────────────────
# 优先级：DB 运行时设置 > 环境变量 HTTPS_PROXY > 无代理
# 注意：main.py 启动时会从 DB 覆盖此值
HTTPS_PROXY: str = os.environ.get("HTTPS_PROXY", os.environ.get("https_proxy", ""))

# ── API Key 前缀 ──
API_KEY_PREFIX: str = "lab-sk-"

# ── Session Affinity 窗口（秒）──
SESSION_AFFINITY_TTL: int = int(os.environ.get("SESSION_AFFINITY_TTL", "300"))  # 默认 5 分钟

# ── API Key 默认过期天数（0 = 永不过期）──
API_KEY_DEFAULT_EXPIRE_DAYS: int = int(os.environ.get("API_KEY_DEFAULT_EXPIRE_DAYS", "0"))

# ── GitHub OAuth ──
GITHUB_CLIENT_ID: str = "Iv1.b507a08c87ecfe98"
GITHUB_SCOPES: str = "read:user"

# ── Copilot API 请求头参数 ──
COPILOT_VERSION: str = "0.26.7"
VSCODE_VERSION: str = "1.104.3"
API_VERSION: str = "2025-04-01"
