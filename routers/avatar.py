"""GitHub 头像本地缓存路由。

首次请求某账号头像时从 GitHub 下载并持久化到 avatar_cache/；
后续直接从本地返回，无需再访问 GitHub。
"""
import os
import re
import asyncio
from pathlib import Path

import httpx
from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

router = APIRouter(tags=["avatar"])

CACHE_DIR = Path(__file__).parent.parent / "avatar_cache"
CACHE_DIR.mkdir(exist_ok=True)

_GITHUB_AVATAR = "https://avatars.githubusercontent.com/{login}?s=64"
_locks: dict[str, asyncio.Lock] = {}


def _cache_path(login: str) -> Path:
    # sanitise login to prevent path traversal
    safe = re.sub(r"[^a-zA-Z0-9_\-]", "_", login)
    return CACHE_DIR / f"{safe}.png"


@router.get("/avatar/{login}")
async def get_avatar(login: str):
    path = _cache_path(login)

    if path.exists():
        return FileResponse(path, media_type="image/png", headers={
            "Cache-Control": "public, max-age=86400",
        })

    # Deduplicate concurrent downloads for the same login
    if login not in _locks:
        _locks[login] = asyncio.Lock()

    async with _locks[login]:
        # Double-check after acquiring lock
        if path.exists():
            return FileResponse(path, media_type="image/png", headers={
                "Cache-Control": "public, max-age=86400",
            })

        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                resp = await client.get(_GITHUB_AVATAR.format(login=login))
            if resp.status_code == 200:
                path.write_bytes(resp.content)
                return Response(
                    content=resp.content,
                    media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"},
                )
        except Exception:
            pass

    # Fallback: redirect to GitHub directly if download failed
    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"https://github.com/{login}.png?size=64", status_code=302)
