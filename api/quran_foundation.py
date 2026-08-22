import asyncio
import html
import time
from typing import Any

import httpx

from api.config import settings


MUSHAF_ID = 1
TOTAL_PAGES = 604
PAGE_CACHE_SECONDS = 6 * 60 * 60
FONT_BASE_URL = "https://verses.quran.foundation/fonts/quran/hafs/v2/woff2"


class QuranFoundationError(RuntimeError):
    pass


class QuranFoundationClient:
    def __init__(self) -> None:
        self._access_token = ""
        self._token_expires_at = 0.0
        self._token_lock = asyncio.Lock()
        self._page_cache: dict[int, tuple[float, dict[str, Any]]] = {}
        self._verse_page_cache: dict[str, tuple[float, int]] = {}

    def _base_urls(self) -> tuple[str, str]:
        if settings.qf_environment == "production":
            return "https://oauth2.quran.foundation", "https://apis.quran.foundation"
        if settings.qf_environment == "prelive":
            return "https://prelive-oauth2.quran.foundation", "https://apis-prelive.quran.foundation"
        raise QuranFoundationError("QF_ENV must be 'prelive' or 'production'")

    async def _get_access_token(self, force_refresh: bool = False) -> str:
        if not settings.qf_client_id or not settings.qf_client_secret:
            raise QuranFoundationError("Quran Foundation credentials are not configured")
        now = time.monotonic()
        if not force_refresh and self._access_token and now < self._token_expires_at:
            return self._access_token
        async with self._token_lock:
            now = time.monotonic()
            if not force_refresh and self._access_token and now < self._token_expires_at:
                return self._access_token
            auth_base, _ = self._base_urls()
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    response = await client.post(
                        f"{auth_base}/oauth2/token",
                        auth=httpx.BasicAuth(settings.qf_client_id, settings.qf_client_secret),
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                        data={"grant_type": "client_credentials", "scope": "content"},
                    )
            except httpx.HTTPError as exc:
                raise QuranFoundationError("Could not connect to Quran Foundation authentication") from exc
            if response.status_code != 200:
                raise QuranFoundationError("Quran Foundation authentication was rejected")
            try:
                payload = response.json()
            except ValueError as exc:
                raise QuranFoundationError("Quran Foundation returned an invalid authentication response") from exc
            access_token = payload.get("access_token")
            if not isinstance(access_token, str) or not access_token:
                raise QuranFoundationError("Quran Foundation returned an invalid access token")
            expires_in = payload.get("expires_in", 3600)
            try:
                ttl = max(60, int(expires_in))
            except (TypeError, ValueError):
                ttl = 3600
            self._access_token = access_token
            self._token_expires_at = time.monotonic() + ttl - min(60, ttl // 4)
            return access_token

    async def _content_get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        _, api_base = self._base_urls()
        for attempt in range(2):
            token = await self._get_access_token(force_refresh=attempt > 0)
            try:
                async with httpx.AsyncClient(timeout=20.0) as client:
                    response = await client.get(
                        f"{api_base}/content/api/v4{path}",
                        params=params,
                        headers={
                            "x-auth-token": token,
                            "x-client-id": settings.qf_client_id,
                        },
                    )
            except httpx.HTTPError as exc:
                raise QuranFoundationError("Could not connect to Quran Foundation content API") from exc
            if response.status_code == 401 and attempt == 0:
                self._access_token = ""
                self._token_expires_at = 0.0
                continue
            if response.status_code != 200:
                raise QuranFoundationError(f"Quran Foundation content request failed with status {response.status_code}")
            try:
                payload = response.json()
            except ValueError as exc:
                raise QuranFoundationError("Quran Foundation returned an invalid response") from exc
            if not isinstance(payload, dict):
                raise QuranFoundationError("Quran Foundation returned an invalid response")
            return payload
        raise QuranFoundationError("Quran Foundation authentication expired")

    async def page_for_verse(self, surah: int, ayah: int) -> int:
        verse_key = f"{surah}:{ayah}"
        cached = self._verse_page_cache.get(verse_key)
        if cached and time.monotonic() - cached[0] < PAGE_CACHE_SECONDS:
            return cached[1]
        payload = await self._content_get(
            "/pages/lookup",
            {"mushaf": MUSHAF_ID, "from": verse_key, "to": verse_key},
        )
        pages = payload.get("pages")
        if not isinstance(pages, dict) or not pages:
            raise QuranFoundationError("No Mushaf page was found for this verse")
        try:
            page_number = int(next(iter(pages)))
        except (TypeError, ValueError, StopIteration) as exc:
            raise QuranFoundationError("Quran Foundation returned an invalid page lookup") from exc
        if not 1 <= page_number <= TOTAL_PAGES:
            raise QuranFoundationError("Quran Foundation returned an invalid page number")
        self._verse_page_cache[verse_key] = (time.monotonic(), page_number)
        return page_number

    async def get_page(self, page_number: int) -> dict[str, Any]:
        if not 1 <= page_number <= TOTAL_PAGES:
            raise ValueError(f"page_number must be between 1 and {TOTAL_PAGES}")
        cached = self._page_cache.get(page_number)
        if cached and time.monotonic() - cached[0] < PAGE_CACHE_SECONDS:
            return cached[1]
        payload = await self._content_get(
            f"/verses/by_page/{page_number}",
            {
                "mushaf": MUSHAF_ID,
                "words": "true",
                "fields": "chapter_id,verse_number,page_number,juz_number,hizb_number",
                "word_fields": "code_v2,text_qpc_hafs,text_uthmani_simple,page_number,line_number,verse_key",
                "per_page": 50,
            },
        )
        page = self._transform_page(page_number, payload)
        self._page_cache[page_number] = (time.monotonic(), page)
        return page

    async def get_page_for_verse(self, surah: int, ayah: int) -> dict[str, Any]:
        return await self.get_page(await self.page_for_verse(surah, ayah))

    @staticmethod
    def _transform_page(page_number: int, payload: dict[str, Any]) -> dict[str, Any]:
        raw_verses = payload.get("verses")
        if not isinstance(raw_verses, list) or not raw_verses:
            raise QuranFoundationError("Quran Foundation returned an empty Mushaf page")
        verses: list[dict[str, Any]] = []
        for raw_verse in raw_verses:
            if not isinstance(raw_verse, dict):
                continue
            verse_key = str(raw_verse.get("verse_key", ""))
            words: list[dict[str, Any]] = []
            for raw_word in raw_verse.get("words") or []:
                if not isinstance(raw_word, dict):
                    continue
                try:
                    word_page = int(raw_word.get("page_number") or page_number)
                    line_number = int(raw_word.get("line_number"))
                    position = int(raw_word.get("position"))
                except (TypeError, ValueError):
                    continue
                if word_page != page_number or not 1 <= line_number <= 15:
                    continue
                words.append({
                    "position": position,
                    "line_number": line_number,
                    "char_type_name": str(raw_word.get("char_type_name", "word")),
                    "code_v2": html.unescape(str(raw_word.get("code_v2") or raw_word.get("text") or "")),
                    "text_qpc_hafs": str(raw_word.get("text_qpc_hafs") or ""),
                    "text_uthmani_simple": str(raw_word.get("text_uthmani_simple") or ""),
                })
            if words:
                verses.append({
                    "verse_key": verse_key,
                    "chapter_id": int(raw_verse.get("chapter_id") or verse_key.split(":", 1)[0]),
                    "verse_number": int(raw_verse.get("verse_number") or verse_key.split(":", 1)[1]),
                    "juz_number": int(raw_verse.get("juz_number") or 1),
                    "hizb_number": int(raw_verse.get("hizb_number") or 1),
                    "words": words,
                })
        if not verses:
            raise QuranFoundationError("Quran Foundation page contained no renderable words")
        return {
            "page_number": page_number,
            "total_pages": TOTAL_PAGES,
            "mushaf_id": MUSHAF_ID,
            "font_url": f"{FONT_BASE_URL}/p{page_number}.woff2",
            "verses": verses,
        }


quran_foundation = QuranFoundationClient()
