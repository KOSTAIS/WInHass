"""Client for the read-only Entopizo Pro public API."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import aiohttp
from yarl import URL

from .const import API_PATH

TIMEOUT = aiohttp.ClientTimeout(total=20)
DEFAULT_RETRY_AFTER = 60
MAX_PAGES = 100


class EntopizoError(Exception):
    """The API could not be reached or did not answer as expected."""


class EntopizoAuthError(EntopizoError):
    """The API key is unknown, expired or revoked."""


class EntopizoScopeError(EntopizoError):
    """The API key may not read this endpoint."""


class EntopizoNotFoundError(EntopizoError):
    """The object does not exist, or the key may not read it."""


class EntopizoRateLimitError(EntopizoError):
    """Too many requests."""

    def __init__(self, message: str, retry_after: int) -> None:
        """Keep how long to wait, in seconds."""
        super().__init__(message)
        self.retry_after = retry_after


def _int_header(response: aiohttp.ClientResponse, name: str) -> int | None:
    try:
        return int(response.headers[name])
    except (KeyError, ValueError):
        return None


class EntopizoClient:
    """Reads the Entopizo Pro API."""

    def __init__(
        self, session: aiohttp.ClientSession, base_url: str, api_key: str
    ) -> None:
        """Set up the client; base_url is the address of Entopizo Pro."""
        self._session = session
        self._base = base_url.rstrip("/") + API_PATH
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        }
        # Requests left in this minute or day, whichever is lower.
        self.remaining: int | None = None

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        url = URL(self._base + path)
        try:
            async with self._session.get(
                url,
                params=params,
                headers=self._headers,
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                self.remaining = _int_header(response, "X-RateLimit-Remaining")
                if response.status == 200:
                    return await response.json(content_type=None)
                raise await self._error(response)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise EntopizoError(
                f"Error talking to Entopizo Pro: {err or type(err).__name__}"
            ) from err

    @staticmethod
    async def _error(response: aiohttp.ClientResponse) -> EntopizoError:
        """Turn an RFC 9457 problem answer into an exception."""
        try:
            problem = await response.json(content_type=None)
        except ValueError:
            problem = None
        if not isinstance(problem, dict):
            problem = {}
        code = problem.get("code")
        text = problem.get("detail") or problem.get("title") or "no details"
        message = f"HTTP {response.status} ({code or 'unknown'}): {text}"

        if response.status == 401:
            return EntopizoAuthError(message)
        if response.status == 429:
            retry_after = _int_header(response, "Retry-After")
            return EntopizoRateLimitError(
                message, max(1, retry_after or DEFAULT_RETRY_AFTER)
            )
        if code == "scope_missing":
            return EntopizoScopeError(message)
        if code == "not_found":
            return EntopizoNotFoundError(message)
        return EntopizoError(message)

    async def _get_all(
        self, path: str, limit: int, params: dict[str, str] | None = None
    ) -> list[dict[str, Any]]:
        """Read every page of a list."""
        query = {**(params or {}), "limit": str(limit)}
        items: list[dict[str, Any]] = []
        for _ in range(MAX_PAGES):
            page = await self._get(path, query)
            if not isinstance(page, dict) or not isinstance(page.get("data"), list):
                raise EntopizoError(f"Unexpected answer from {path}")
            items.extend(page["data"])
            if not (cursor := page.get("nextCursor")):
                return items
            query["cursor"] = cursor
        raise EntopizoError(f"Too many pages from {path}")

    async def vehicles(self) -> list[dict[str, Any]]:
        """Return the vehicles the key may read."""
        return await self._get_all("/vehicles", 500)

    async def positions(self) -> list[dict[str, Any]]:
        """Return the latest position of every vehicle that ever reported."""
        return await self._get_all("/positions", 500)

    async def position_details(self, vehicle_id: str) -> dict[str, Any]:
        """Return the position of a vehicle with voltages, driver, odometer."""
        details = await self._get(f"/vehicles/{vehicle_id}/position")
        if not isinstance(details, dict):
            raise EntopizoError("Unexpected answer for a vehicle position")
        return details

    async def sensors(self) -> list[dict[str, Any]]:
        """Return the named sensors of every vehicle."""
        return await self._get_all("/sensors", 100)

    async def maintenance(self) -> list[dict[str, Any]]:
        """Return each maintenance schedule on each vehicle."""
        return await self._get_all("/maintenance", 500)

    async def events(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Return the events of a period, newest first."""
        return await self._get_all(
            "/events",
            500,
            {
                "from": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "to": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
