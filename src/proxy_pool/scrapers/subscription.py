"""Subscription scraper — imports proxies from Clash/V2Ray/SingBox subscription URLs.

Inspired by Resin's subscription management and aggregator's shared subscriptions.
"""

from __future__ import annotations

import logging
import time

import httpx

from ..domain.proxy import ProxyEndpoint
from ..infrastructure.subscription_parser import parse_subscription
from . import BaseScraper, ScrapeResult

logger = logging.getLogger("proxy_pool.scrapers.subscription")

# ─── Well-known free subscription sources (from aggregator Issue #91 and community) ───
DEFAULT_SUBSCRIPTIONS: list[tuple[str, str, str]] = [
    # name, url, format
    ("mahdibland/V2RayAggregator", "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge_base64.txt", "v2ray"),
    ("peasoft/NoMoreWalls", "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list_raw.txt", "v2ray"),
    ("freefq/free", "https://raw.githubusercontent.com/freefq/free/master/v2", "v2ray"),
    ("aiboboxx/v2rayfree", "https://raw.githubusercontent.com/aiboboxx/v2rayfree/main/v2", "v2ray"),
    ("mfuu/v2ray", "https://raw.githubusercontent.com/mfuu/v2ray/master/v2ray", "v2ray"),
    ("ermaozi/get_subscribe", "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt", "v2ray"),
    ("barry-far/V2ray-Configs", "https://raw.githubusercontent.com/barry-far/V2ray-Configs/main/Sub1.txt", "v2ray"),
]


class SubscriptionScraper(BaseScraper):
    """Import proxies from Clash/V2Ray/SingBox subscription URLs."""

    name = "subscription"

    def __init__(
        self,
        subscriptions: list[tuple[str, str, str]] | None = None,
        timeout: float = 20.0,
        include_defaults: bool = True,
    ) -> None:
        self.timeout = timeout
        self._subscriptions: list[tuple[str, str, str]] = []
        if include_defaults:
            self._subscriptions.extend(DEFAULT_SUBSCRIPTIONS)
        if subscriptions:
            self._subscriptions.extend(subscriptions)

    def add_subscription(self, name: str, url: str, fmt: str = "auto") -> None:
        self._subscriptions.append((name, url, fmt))

    async def scrape(self) -> ScrapeResult:
        start = time.monotonic()
        all_proxies: list[ProxyEndpoint] = []
        errors: list[str] = []
        seen: set[str] = set()

        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            for name, url, fmt in self._subscriptions:
                try:
                    resp = await client.get(url)
                    resp.raise_for_status()
                    proxies = parse_subscription(resp.text, fmt)
                    for p in proxies:
                        if p.key not in seen:
                            seen.add(p.key)
                            all_proxies.append(p)
                    logger.info(f"[{name}] fetched {len(proxies)} proxies (fmt={fmt})")
                except Exception as e:
                    errors.append(f"[{name}] {e}")
                    logger.warning(f"[{name}] failed: {e}")

        elapsed = time.monotonic() - start
        logger.info(f"SubscriptionScraper: {len(all_proxies)} unique proxies from {len(self._subscriptions)} subs in {elapsed:.1f}s")
        return ScrapeResult(source=self.name, proxies=all_proxies, errors=errors, elapsed_seconds=elapsed)
