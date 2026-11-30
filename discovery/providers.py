"""Data access. Two sources, one shape.

LiveProvider calls HarvestAPI's LinkedIn endpoints through Firecrawl Alexandria, a licensed
third-party data API (no LinkedIn login, cookies or scraping on our side).
RecordedProvider replays a capture of the same calls, so the app is gradeable without a key.
Both return the provider's raw `elements` lists; normalisation happens in pipeline.py.
"""

import asyncio
import json
import os
from pathlib import Path

import httpx

FIRECRAWL_SCRAPE = "https://api.firecrawl.dev/v2/scrape"
RECORDED_DIR = Path(__file__).resolve().parent.parent / "data" / "recorded"
MAX_COMMENT_PAGES = 5  # 50 comments a page; a viral post is capped at 250 and flagged in stats


class ProviderError(RuntimeError):
    pass


class LiveProvider:
    name = "HarvestAPI LinkedIn API via Firecrawl Alexandria (live)"

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("FIRECRAWL_API_KEY")
        if not self.api_key:
            raise ProviderError("FIRECRAWL_API_KEY is not set, so live LinkedIn data is unavailable.")

    async def _call(self, client: httpx.AsyncClient, capability: str, options: dict) -> dict:
        body = {"alexandria": {"provider": "harvestapi", "capability": capability, "options": options}}
        r = await client.post(FIRECRAWL_SCRAPE, json=body, headers={"Authorization": f"Bearer {self.api_key}"})
        if r.status_code != 200:
            raise ProviderError(f"Firecrawl {capability} returned HTTP {r.status_code}: {r.text[:300]}")
        item = (r.json().get("data") or {}).get("alexandria", [{}])[0]
        data = item.get("data") or {}
        if item.get("error") or data.get("error"):
            raise ProviderError(f"{capability} failed: {item.get('error') or data.get('error')}")
        return data

    async def search_posts(self, phrase: str) -> list[dict]:
        async with httpx.AsyncClient(timeout=90) as c:
            data = await self._call(c, "linkedin/search-posts", {"search": phrase, "sortBy": "date"})
        return data.get("elements", [])

    async def get_posts(self, urls: list[str]) -> list[dict]:
        async with httpx.AsyncClient(timeout=90) as c:
            results = await asyncio.gather(*(self._call(c, "linkedin/post", {"url": u}) for u in urls))
        return [{**(d.get("element") or {}), "linkedinUrl": u} for d, u in zip(results, urls)]

    async def _comments(self, c: httpx.AsyncClient, post_url: str) -> list[dict]:
        out, page = [], 1
        while page <= MAX_COMMENT_PAGES:
            data = await self._call(c, "linkedin/post-comments", {"post": post_url, "sortBy": "date", "page": page})
            out += data.get("elements", [])
            if page >= (data.get("pagination") or {}).get("totalPages", 1):
                break
            page += 1
        return out

    async def comments(self, post_urls: list[str]) -> dict[str, list[dict]]:
        async with httpx.AsyncClient(timeout=90) as c:
            results = await asyncio.gather(*(self._comments(c, u) for u in post_urls))
        return dict(zip(post_urls, results))


class RecordedProvider:
    """Replays data/recorded/<slug>.json, captured from the live provider (see its `captured` block)."""

    def __init__(self, phrase: str):
        path = RECORDED_DIR / f"{slug(phrase)}.json"
        if not path.exists():
            have = ", ".join(p.stem for p in RECORDED_DIR.glob("*.json"))
            raise ProviderError(f"No recorded run for '{phrase}'. Recorded phrases: {have}. Use live mode.")
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.name = f"Recorded live run ({self.data['captured']['provider']}, {self.data['captured']['at']})"

    async def search_posts(self, phrase: str) -> list[dict]:
        return self.data["search_posts"]["elements"]

    async def get_posts(self, urls: list[str]) -> list[dict]:
        raise ProviderError("Supplied-URL mode needs live access (FIRECRAWL_API_KEY).")

    async def comments(self, post_urls: list[str]) -> dict[str, list[dict]]:
        return {u: self.data["post_comments"].get(u, []) for u in post_urls}


def slug(phrase: str) -> str:
    return "-".join("".join(ch if ch.isalnum() else " " for ch in phrase.lower()).split())


def get_provider(mode: str, phrase: str):
    return RecordedProvider(phrase) if mode == "recorded" else LiveProvider()
