# Changelog

## Development History

This project was developed iteratively. Below is a summary of major milestones.

---

### v0.1.0 — Project Foundation
- Initial FastAPI backend: device flow auth, API key management, GitHub Copilot proxy
- Vue 3 frontend scaffold: Dashboard, Accounts, API Keys, Add Account views
- SQLite database with `github_accounts`, `api_keys`, `usage_records` tables
- Load balancing across multiple Copilot accounts (quota-aware, session affinity)
- OpenAI Chat Completions `/v1/chat/completions` proxy
- 35 backend tests passing

### v0.2.0 — User Auth, Admin Panel, API Compatibility
- User registration/login with bcrypt passwords and session tokens
- Per-user account isolation (users see only their own accounts and API keys)
- Admin panel: manage users, toggle admin, view all keys/accounts
- Anthropic Messages API `/v1/messages` — streaming and non-streaming
- OpenAI Responses API `/v1/responses` — streaming and non-streaming
- `services/anthropic_compat.py`: bidirectional OAI↔Anthropic format conversion
- `services/openai_compat.py`: request/response normalization

### v0.3.0 — Frontend Redesign (Dark Theme)
- Full dark theme redesign with glassmorphism cards, gradient accents
- `LoginView.vue`: animated login/register with eye toggle
- `App.vue`: dark sidebar, gradient logo, user avatar, session-aware nav
- API documentation page with syntax-highlighted code examples
- Toast notification system
- Avatar cache endpoint with color-hash fallback

### v0.4.0 — Feature Completeness & Bug Fixes
- Router guard fixes (redirect unauthenticated to `/login`)
- Account toggle (enable/disable Copilot accounts) with reactive UI
- API key enable/disable, usage history per key
- Image input (vision) passthrough testing
- Proxy config page for runtime settings
- All frontend views: Accounts, ApiKeys, AddAccount, ApiDocs, Admin

### v0.5.0 — Performance & Production
- `normalize_request` / `normalize_response` for OpenAI spec compliance
- `normalize_extract_chunk`: single-pass SSE chunk normalization + metadata extraction
- Production deploy script (`deploy.sh`), dev script (`dev.sh`)
- SQLite WAL mode, connection pool tuning
- Streaming log SSE endpoint (`/api/admin/logs/stream`)
- Proxy hot-reload on settings change

### v0.6.0 — Codex / Responses API, SSE Logs, Mobile
- Codex models: route to `/v1/responses` (Copilot `needs_responses_api()` detection)
- Model normalization: alias mapping, canonical ID resolution
- SSE log streaming in admin UI
- Full mobile responsive overhaul (sidebar collapse, hamburger menu)
- GitHub account requirement enforcement for non-public models
- `@ProviderName` routing syntax for forced provider selection

### v0.7.0 — Third-Party Provider Integration
- `ext_providers` + `ext_provider_models` DB tables
- Third-party provider CRUD API (`/api/providers/*`)
- `services/provider_proxy.py`: forward to OpenAI-compatible or Anthropic-type endpoints
- `services/provider_load_balancer.py`: priority-based provider selection
- `_stream_anthropic_provider_to_oai`: Anthropic SSE → OAI SSE conversion
- Provider priority system with fallback to Copilot pool

### v0.8.0 — Quota, Dashboard & Backup
- Quota fetchers for GitHub Copilot (individual/business) and MiniMax
- Quota-aware load balancing: prefer accounts with remaining quota
- Backup system: scheduled SQLite backups, restore from backup
- Dashboard: usage charts, model distribution donut, top users table
- Real-time WebSocket dashboard updates
- Hourly usage trend chart

### v0.9.0 — Model Management, Registration Control
- Registration control: open/invite-only/closed modes
- Admin user creation tool
- Model context window info display (max tokens, context length)
- Third-party model editor: edit caps, vision/tool support flags
- Model cards with provider badges and capability icons
- DB migration for `ext_provider_models` new columns

### v0.10.0 — Streaming Fixes, Quota Dashboard
- Copy buttons on code blocks (API docs, usage examples)
- Streaming SSE robustness: handle empty streams, missing `[DONE]`
- `message_stop` event fix for Anthropic Claude tool calling via AstrBot
- Copilot streaming `tool_calls.index` normalization (1-based → 0-based)
- `_stream_anthropic_provider_to_oai`: tool_use block handling for MiniMax streaming
- OpenAI SDK `AssertionError` fix: emit synthetic error chunk on empty stream

### v0.11.0 — Tool Calling & Non-Streaming Fixes
- `_copilot_chat_non_stream`: internal streaming workaround for Copilot `tool_calls=null` bug
- CodexManager non-streaming SSE parse fix (`_parse_anthropic_sse`)
- DB migration: 6 missing columns in `ext_provider_models`
- Dashboard: third-party models in top-models chart, donut hover tooltips
- Dashboard: quota overview replacing average latency widget

### v0.12.0 — Model Name Normalization (Claude Code Support)
- `_normalize_model_name()`: strip date suffixes, restore version dots
  - `claude-sonnet-4-6-20250714` → `claude-sonnet-4.6`
  - `gpt-4o-2024-11-20` → `gpt-4o`
- Applied to `/v1/chat/completions`, `/v1/messages`, `/v1/responses`
- Response `model` field and all usage/log records use normalized name
- `normalize_extract_chunk(override_model=...)`: streaming chunks reflect normalized name
