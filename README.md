# Copilot Hub

> GitHub Copilot 账号共享网关。将多个 Copilot 账号池化，对外提供兼容 OpenAI / Anthropic 标准的统一 API，带有 Web 管理界面。

[![Docker](https://img.shields.io/docker/pulls/2nde1ement/copilot-hub.svg)](https://hub.docker.com/r/2nde1ement/copilot-hub)

---

## 功能概览

### 核心能力
- **多账号池化**：多个 GitHub Copilot 账号统一管理，自动负载均衡
- **配额感知调度**：优先选择剩余配额充足的账号，避免 429
- **会话亲和**：同一 API Key 的连续请求尽量命中同一账号，保持上下文连贯
- **第三方供应商**：同时接入任意 OpenAI 兼容或 Anthropic 类型的第三方接口（MiniMax、GLM、Gemini 等）

### API 兼容层
| 端点 | 协议 | 说明 |
|------|------|------|
| `POST /v1/chat/completions` | OpenAI Chat | 流式 / 非流式，工具调用 |
| `POST /v1/messages` | Anthropic Messages | 流式 / 非流式，工具调用 |
| `POST /v1/responses` | OpenAI Responses | Codex 系列模型 |
| `POST /v1/embeddings` | OpenAI Embeddings | 文本向量化 |
| `GET  /v1/models` | OpenAI Models | 返回所有可用模型列表 |

> 支持通过 `model@ProviderName` 语法强制路由到指定供应商

### 用户系统
- 注册 / 登录（bcrypt 密码 + 服务端 Session）
- 每用户独立 API Key（可重置、可禁用、可设置过期）
- 通过 GitHub Device Flow 绑定自己的 Copilot 账号

### 管理后台
- 用户管理：开启/关闭注册、提拔管理员、强制重置密码
- 账号管理：查看所有 Copilot 账号状态、配额、SKU 类型
- 第三方供应商：增删改查，支持设置优先级、模型能力参数
- 备份管理：定时备份 SQLite，支持在线恢复

---

## 快速开始

### 环境要求

| 操作系统 | 依赖 |
|---------|------|
| Linux / macOS | Python 3.12+, Node.js 18+, [uv](https://astral.sh/uv), pnpm/npm |
| Windows | Python 3.12+, Node.js 18+, [uv](https://astral.sh/uv), pnpm/npm |

### Linux/macOS

```bash
# 克隆项目
git clone https://github.com/2ndElement/copilot-hub
cd copilot-hub

# 启动开发环境
bash dev.sh
```

### Windows

```powershell
# 克隆项目
git clone https://github.com/2ndElement/copilot-hub
cd copilot-hub

# 运行安装脚本
powershell -ExecutionPolicy Bypass -File install.ps1

# 启动服务
cmd /c start.bat
```

### Docker

```bash
docker run -d \
  --name copilot-hub \
  -p 8000:8000 \
  -v $(pwd)/data:/app/data \
  2nde1ement/copilot-hub
```

访问地址：`http://localhost:8000`

---

## 生产部署

### Linux

```bash
# 一键部署
bash deploy.sh

# 仅更新后端
bash deploy.sh --no-build
```

### Windows

```powershell
# 安装依赖
powershell -ExecutionPolicy Bypass -File install.ps1

# 启动
cmd /c start.bat
```

---

## 配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `PORT` | `8000` | 监听端口 |
| `DB_PATH` | `copilot_hub.db` | SQLite 数据库路径 |
| `REGISTRATION_MODE` | `open` | `open` / `invite` / `closed` |
| `HTTPS_PROXY` | - | 代理地址 |

---

## API 使用

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer lab-sk-xxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "claude-sonnet-4.6",
    "messages": [{"role": "user", "content": "你好"}]
  }'
```

---

## 项目结构

```
copilot-hub/
├── main.py                  # FastAPI 入口
├── config.py               # 配置管理
├── database.py             # SQLite 建表
├── crypto.py               # Token 加解密
├── deploy.sh               # Linux 部署脚本
├── dev.sh                  # 开发启动脚本
├── start.bat               # Windows 启动脚本
├── install.ps1             # Windows 安装脚本
├── routers/                # API 路由
├── services/               # 业务逻辑
└── frontend/               # Vue 3 前端
```

---

## 许可证

MIT License
