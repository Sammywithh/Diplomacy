"""Optional asynchronous, non-blocking Discord webhook notifications."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

_ALLOWED_SCHEMES = frozenset({"http", "https"})


def _sanitize_url_for_log(url: str) -> str:
    """Return only scheme and host so webhook secrets are never written to logs."""
    try:
        parsed = urlparse(url)
        if parsed.scheme and parsed.hostname:
            return f"{parsed.scheme}://{parsed.hostname}"
    except ValueError:
        pass
    return "<invalid-url>"


def validate_webhook_url(url: str | None) -> str | None:
    """Normalize and validate an optional webhook URL (http/https only).

    Returns ``None`` when input is ``None`` or blank. Raises ``ValueError`` for
    unsupported schemes or malformed URLs.
    """
    if url is None:
        return None
    stripped = url.strip()
    if not stripped:
        return None
    parsed = urlparse(stripped)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise ValueError("Webhook URL must use http:// or https://.")
    if not parsed.hostname:
        raise ValueError("Webhook URL must include a valid hostname.")
    if parsed.username or parsed.password:
        raise ValueError("Webhook URL must not include embedded credentials.")
    return stripped


def is_valid_webhook_url(url: str | None) -> bool:
    """Return True if ``url`` is a syntactically valid http(s) webhook URL."""
    if not url:
        return False
    try:
        return validate_webhook_url(url) is not None
    except ValueError:
        return False


async def send_discord_notification(
    webhook_url: str | None,
    *,
    content: str,
    timeout_seconds: float = 5.0,
) -> bool:
    """Send a Discord webhook message without ever raising or blocking phase flow.

    Returns ``True`` when Discord accepted the request (2xx), ``False`` otherwise.
    """
    if not webhook_url:
        return False
    try:
        validated = validate_webhook_url(webhook_url)
    except ValueError:
        logger.warning(
            "Skipping Discord webhook with invalid URL (%s)",
            _sanitize_url_for_log(webhook_url),
        )
        return False

    if not validated:
        return False

    target_label = _sanitize_url_for_log(validated)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await client.post(validated, json={"content": content})
            if 200 <= response.status_code < 300:
                return True
            logger.warning(
                "Discord webhook %s returned HTTP %s",
                target_label,
                response.status_code,
            )
            return False
    except httpx.TimeoutException:
        logger.warning("Discord webhook %s timed out after %.1fs", target_label, timeout_seconds)
        return False
    except Exception as exc:  # noqa: BLE001 — broken webhook must never break adjudication
        logger.warning(
            "Discord webhook %s failed: %s",
            target_label,
            type(exc).__name__,
        )
        return False
