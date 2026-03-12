"""一键安装脚本路由。

POST /install/sign          → { token }  (session 鉴权，加密 API Key，24h 有效)
GET  /install/claude-code.sh?token=<tok> → 个性化 bash 脚本
GET  /install/opencode.sh?token=<tok>    → 个性化 bash 脚本

token = AES-256-GCM( "<raw_key>:<unix_ts>" )，URL-safe base64
24 小时后自动失效，明文 URL 中不暴露原始 Key。
"""
import hashlib
import time

import aiosqlite
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse

from config import DB_PATH
from crypto import decrypt, encrypt
from routers.deps import SessionContext, require_session

router = APIRouter(prefix="/install", tags=["install"])

_TOKEN_TTL = 86400          # 24 小时
_TOKEN_SEP = ":"            # 分隔符（raw_key 本身不含冒号）


# ── 生成 token ────────────────────────────────────────────────────────────────

class _SignResp(dict):
    pass


@router.post("/sign")
async def sign_install_token(
    api_key: str = Body(..., embed=True, description="raw API key"),
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(lambda: None),   # unused, kept for signature clarity
):
    """
    验证 raw API Key 属于当前 session 用户，返回加密 token。
    前端拼接：{base_url}/install/claude-code.sh?token=<token>
    """
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()
    now = int(time.time())

    async with aiosqlite.connect(DB_PATH) as _db:
        async with _db.execute(
            "SELECT user_id, is_active, expires_at FROM api_keys WHERE key_hash = ?",
            (key_hash,),
        ) as cur:
            row = await cur.fetchone()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API Key 不存在")
    user_id, is_active, expires_at = row
    if user_id != sess.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权操作该 Key")
    if not is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="API Key 已禁用")
    if expires_at and expires_at < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="API Key 已过期")

    payload = f"{api_key}{_TOKEN_SEP}{now}"
    token = encrypt(payload)
    return {"token": token}


# ── 解密 & 校验 ───────────────────────────────────────────────────────────────

_INVALID_SCRIPT = """\
#!/bin/bash
echo "❌ 链接无效或已过期，请重新在 Copilot Hub 生成安装地址。"
exit 1
"""


async def _resolve_token(token: str) -> str | None:
    """解密 token → 返回 raw API key；失效/无效返回 None。"""
    try:
        payload = decrypt(token)
    except Exception:
        return None

    # payload 格式: "<raw_key>:<ts>"
    sep_pos = payload.rfind(_TOKEN_SEP)
    if sep_pos == -1:
        return None
    raw_key = payload[:sep_pos]
    try:
        ts = int(payload[sep_pos + 1:])
    except ValueError:
        return None

    # 检查时间戳
    if int(time.time()) - ts > _TOKEN_TTL:
        return None

    # 校验 Key 仍有效
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT is_active, expires_at FROM api_keys WHERE key_hash = ?",
            (key_hash,),
        ) as cur:
            row = await cur.fetchone()
    if not row:
        return None
    is_active, expires_at = row
    if not is_active:
        return None
    if expires_at and expires_at < now:
        return None
    return raw_key


def _origin(request: Request) -> str:
    return str(request.base_url).rstrip("/")


# ── 脚本端点 ──────────────────────────────────────────────────────────────────

@router.get("/claude-code.sh", response_class=PlainTextResponse)
async def claude_code_install(
    request: Request,
    token: str = Query(..., description="由 /install/sign 生成的安装 token"),
):
    raw_key = await _resolve_token(token)
    if not raw_key:
        return PlainTextResponse(_INVALID_SCRIPT, media_type="text/plain; charset=utf-8")

    base_url = _origin(request)
    script = f"""\
#!/bin/bash
# Claude Code 一键安装与配置脚本（由实验室 Copilot Hub 生成）
# 此链接 24 小时内有效，请勿分享给他人。
set -e

BASE_URL="{base_url}"
API_KEY="{raw_key}"

echo "🔧 正在安装 Claude Code..."

OS="$(uname -s)"

# 安装（优先 curl 官方脚本，备用 npm）
if curl -fsSL https://claude.ai/install.sh | bash; then
  echo "✅ Claude Code 安装完成（官方脚本）"
elif command -v npm &>/dev/null; then
  echo "🔄 官方脚本不可用，尝试 npm..."
  npm install -g @anthropic-ai/claude-code
elif [[ "$OS" == "Darwin" ]]; then
  if command -v brew &>/dev/null; then
    brew install --cask claude-code
  else
    echo "🍺 正在安装 Homebrew..."
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    brew install --cask claude-code
  fi
else
  echo "❌ 无法自动安装，请访问 https://claude.ai/install.sh 手动安装"
  exit 1
fi

# 自动将 ~/.local/bin 加入 PATH（去重写入）
_add_path_if_missing() {{
  local rc_file="$1"
  local export_line='export PATH="$HOME/.local/bin:$PATH"'
  if [[ -f "$rc_file" ]] && grep -qF '.local/bin' "$rc_file"; then
    return
  fi
  echo "" >> "$rc_file"
  echo "# Added by Copilot Hub install script" >> "$rc_file"
  echo "$export_line" >> "$rc_file"
  echo "📌 已写入 $rc_file"
}}

if [[ "$OS" != "Darwin" ]]; then
  [[ -f ~/.bashrc ]] && _add_path_if_missing ~/.bashrc
  [[ -f ~/.zshrc  ]] && _add_path_if_missing ~/.zshrc
  export PATH="$HOME/.local/bin:$PATH"
fi

# 写入代理配置
echo "📝 正在写入配置..."
mkdir -p ~/.claude
cat > ~/.claude/settings.json <<'SETTINGS_EOF'
{{
  "env": {{
    "ANTHROPIC_BASE_URL": "{base_url}",
    "ANTHROPIC_AUTH_TOKEN": "{raw_key}"
  }}
}}
SETTINGS_EOF

echo ""
echo "🎉 配置完成！进入项目目录执行 'claude' 即可使用。"
echo "   首次启动时选择 Skip 跳过 Anthropic 登录即可。"
"""
    return PlainTextResponse(script, media_type="text/plain; charset=utf-8")


@router.get("/opencode.sh", response_class=PlainTextResponse)
async def opencode_install(
    request: Request,
    token: str = Query(..., description="由 /install/sign 生成的安装 token"),
):
    raw_key = await _resolve_token(token)
    if not raw_key:
        return PlainTextResponse(_INVALID_SCRIPT, media_type="text/plain; charset=utf-8")

    base_url = _origin(request)
    script = (
        "#!/bin/bash\n"
        "# OpenCode 一键安装与配置脚本（由实验室 Copilot Hub 生成）\n"
        "# 此链接 24 小时内有效，请勿分享给他人。\n"
        "set -e\n\n"
        f'BASE_URL="{base_url}/v1"\n'
        f'API_KEY="{raw_key}"\n\n'
        'echo "🔧 正在安装 OpenCode..."\n\n'
        "if ! command -v npm &>/dev/null; then\n"
        '  if [[ "$(uname -s)" == "Darwin" ]]; then\n'
        "    if command -v brew &>/dev/null; then\n"
        "      brew install node\n"
        "    else\n"
        '      echo "🍺 正在安装 Homebrew..."\n'
        '      /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"\n'
        "      brew install node\n"
        "    fi\n"
        "  else\n"
        '    echo "❌ 未找到 npm，请先安装 Node.js (https://nodejs.org)"\n'
        "    exit 1\n"
        "  fi\n"
        "fi\n\n"
        "npm install -g opencode-ai\n\n"
        'echo "✅ OpenCode 安装完成"\n'
        'echo "📝 正在写入配置..."\n\n'
        "mkdir -p ~/.config/opencode\n"
        "cat > ~/.config/opencode/opencode.json <<'OC_EOF'\n"
        "{\n"
        '  "$schema": "https://opencode.ai/config.json",\n'
        '  "provider": {\n'
        '    "lab": {\n'
        '      "npm": "@ai-sdk/openai-compatible",\n'
        '      "options": {\n'
        f'        "apiKey": "{raw_key}",\n'
        f'        "baseURL": "{base_url}/v1"\n'
        "      },\n"
        '      "models": {\n'
        '        "claude-sonnet-4.6": { "name": "Claude Sonnet 4.6" },\n'
        '        "claude-opus-4.6": { "name": "Claude Opus 4.6" },\n'
        '        "gpt-5.3-codex": { "name": "GPT-5.3-Codex" },\n'
        '        "glm-5": { "name": "GLM-5" },\n'
        '        "qwen3.5-plus": { "name": "Qwen3.5 Plus" },\n'
        '        "MiniMax-2.5": { "name": "MiniMax 2.5" }\n'
        "      }\n"
        "    }\n"
        "  },\n"
        '  "model": "lab/claude-sonnet-4.6"\n'
        "}\n"
        "OC_EOF\n\n"
        'echo ""\n'
        'echo "🎉 OpenCode 配置完成！执行 \'opencode\' 即可使用。"\n'
        '    echo "   默认使用 claude-sonnet-4.6，可通过 /model 命令切换模型。"\n'
    )
    return PlainTextResponse(script, media_type="text/plain; charset=utf-8")
