"""Bounded, allowlisted face proxy, adapted from the old website's face route.

Only URLs in the bundled catalog are ever fetched. Never proxy a user-supplied URL.
Memory caching is intentionally bounded for small free-tier deployments.
"""
import asyncio
import re
import time
from collections import OrderedDict
from urllib.parse import urlparse

import httpx

from app.catalog import CATALOG

MAX_BYTES = 1_500_000
CACHE_SIZE = 256
CACHE_TTL = 24 * 60 * 60
FAILURE_TTL = 60
_cache = OrderedDict()
_locks = {}
_limit = asyncio.Semaphore(8)


def face_urls(pid):
    player = CATALOG.get(pid)
    url = player.get('face', '') if player else ''
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.netloc != 'cdn.sofifa.net' or not re.fullmatch(r'/players/\d+/\d+/\d+_240\.png', parsed.path) or parsed.query or parsed.fragment:
        return []
    versions = [url]
    for ver in ('25','24','23','22'):
        alt = re.sub(r'/\d+_240\.png$', f'/{ver}_240.png', url)
        if alt not in versions: versions.append(alt)
    return versions


async def get_face(pid):
    hit = _cache.get(pid)
    if hit and hit[0] > time.monotonic():
        _cache.move_to_end(pid)
        return hit[1]
    urls = face_urls(pid)
    if not urls: return None
    # Each player ID shares its in-flight fetch; lock entries are cleaned up afterwards.
    lock = _locks.setdefault(pid, asyncio.Lock())
    async with lock:
        hit = _cache.get(pid)
        if hit and hit[0] > time.monotonic(): return hit[1]
        data = None
        async with _limit:
            try:
                async with httpx.AsyncClient(timeout=4, follow_redirects=False, headers={'User-Agent':'Mozilla/5.0 (compatible; AuctionBot/1.0)'}) as client:
                    for url in urls:
                        async with client.stream('GET',url) as response:
                            if response.status_code == 404: continue
                            if response.status_code != 200: break
                            content = bytearray()
                            async for chunk in response.aiter_bytes():
                                content.extend(chunk)
                                if len(content) > MAX_BYTES: break
                            if len(content) <= MAX_BYTES and content.startswith(b'\x89PNG\r\n\x1a\n'):
                                data = bytes(content)
                            break
            except (httpx.HTTPError, OSError):
                pass
        _cache[pid] = (time.monotonic() + (CACHE_TTL if data else FAILURE_TTL), data)
        _cache.move_to_end(pid)
        while len(_cache) > CACHE_SIZE: _cache.popitem(last=False)
    # Keep a lock if another waiter still holds a reference to it.
    if not lock.locked() and not getattr(lock, '_waiters', None): _locks.pop(pid, None)
    return data
