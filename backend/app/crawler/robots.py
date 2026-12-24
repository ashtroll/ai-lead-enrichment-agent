"""Minimal robots.txt respect, fetched over plain HTTP (not through the browser)."""
from __future__ import annotations

import urllib.robotparser as robotparser

import httpx

from app.core.logging import get_logger

logger = get_logger("crawler.robots")

_cache: dict[str, robotparser.RobotFileParser] = {}


async def get_robot_parser(base_url: str, user_agent: str, timeout: float = 8.0) -> robotparser.RobotFileParser:
    if base_url in _cache:
        return _cache[base_url]

    parser = robotparser.RobotFileParser()
    robots_url = base_url.rstrip("/") + "/robots.txt"
    parser.set_url(robots_url)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(robots_url, headers={"User-Agent": user_agent})
        if resp.status_code == 200:
            parser.parse(resp.text.splitlines())
        else:
            # No robots.txt or inaccessible -> treat as "allow all" per common convention.
            parser.parse([])
    except Exception as exc:  # noqa: BLE001 - network is inherently unreliable here
        logger.info("robots.txt fetch failed, defaulting to allow", extra={"extra_fields": {"url": robots_url, "error": str(exc)}})
        parser.parse([])

    _cache[base_url] = parser
    return parser


async def is_allowed(base_url: str, path_url: str, user_agent: str) -> bool:
    parser = await get_robot_parser(base_url, user_agent)
    try:
        return parser.can_fetch(user_agent, path_url)
    except Exception:  # noqa: BLE001
        return True
