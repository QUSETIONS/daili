"""Free proxy list scraper — scrapes 20+ public proxy list sources.

Inspired by aggregator's multi-source crawling approach.
"""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

from ..domain.proxy import ProxyEndpoint
from . import BaseScraper, ScrapeResult

logger = logging.getLogger("proxy_pool.scrapers.free_proxy_list")

# ─── Free proxy list sources (plain text: one proxy per line) ───
PLAIN_TEXT_SOURCES: list[tuple[str, str]] = [
    # TheSpeedX — one of the largest maintained lists
    ("TheSpeedX/http", "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt"),
    ("TheSpeedX/socks5", "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt"),
    ("TheSpeedX/socks4", "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks4.txt"),
    # monosans
    ("monosans/http", "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt"),
    ("monosans/socks5", "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks5.txt"),
    ("monosans/socks4", "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks4.txt"),
    # ShiftyTR
    ("ShiftyTR/http", "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/http.txt"),
    ("ShiftyTR/https", "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/https.txt"),
    ("ShiftyTR/socks5", "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/socks5.txt"),
    # clarketm
    ("clarketm", "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt"),
    # jetkai
    ("jetkai/http", "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-http.txt"),
    ("jetkai/https", "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-https.txt"),
    ("jetkai/socks5", "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-socks5.txt"),
    # hookzof
    ("hookzof", "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt"),
    # roosterkid
    ("roosterkid/http", "https://raw.githubusercontent.com/roosterkid/openproxylist/main/HTTPS_RAW.txt"),
    ("roosterkid/socks5", "https://raw.githubusercontent.com/roosterkid/openproxylist/main/SOCKS5_RAW.txt"),
    # mmpx12
    ("mmpx12/http", "https://raw.githubusercontent.com/mmpx12/proxy-list/master/http.txt"),
    ("mmpx12/https", "https://raw.githubusercontent.com/mmpx12/proxy-list/master/https.txt"),
    ("mmpx12/socks5", "https://raw.githubusercontent.com/mmpx12/proxy-list/master/socks5.txt"),
    # sunny9577
    ("sunny9577/http", "https://raw.githubusercontent.com/sunny9577/proxy-scraper/master/generated/http_proxies.txt"),
    ("sunny9577/socks5", "https://raw.githubusercontent.com/sunny9577/proxy-scraper/master/generated/socks5_proxies.txt"),
]


def _infer_scheme(source_name: str) -> str:
    """Infer proxy scheme from source name tag."""
    lower = source_name.lower()
    if "socks5" in lower:
        return "socks5"
    if "socks4" in lower:
        return "socks4"
    if "https" in lower:
        return "http"  # HTTPS proxy is still accessed via HTTP CONNECT
    return "http"


def _parse_plain_text(text: str, scheme: str, source: str) -> list[ProxyEndpoint]:
    """Parse IP:PORT lines into ProxyEndpoints."""
    results: list[ProxyEndpoint] = []
    for line in text.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(":")
        if len(parts) < 2:
            continue
        host = parts[0].strip()
        try:
            port = int(parts[1].strip())
        except ValueError:
            continue
        if port < 1 or port > 65535:
            continue
        # Basic hostname validation
        if not host or host.count(".") < 1:
            continue
        results.append(ProxyEndpoint(scheme=scheme, host=host, port=port))
    return results


class FreeProxyListScraper(BaseScraper):
    """Scrape 20+ free proxy list sources from GitHub and other public repos."""

    name = "free_proxy_list"

    def __init__(self, timeout: float = 15.0, max_concurrent: int = 10) -> None:
        self.timeout = timeout
        self.max_concurrent = max_concurrent

    async def scrape(self) -> ScrapeResult:
        start = time.monotonic()
        all_proxies: list[ProxyEndpoint] = []
        errors: list[str] = []
        seen: set[str] = set()

        semaphore = asyncio.Semaphore(self.max_concurrent)

        async def fetch_one(name: str, url: str) -> list[ProxyEndpoint]:
            async with semaphore:
                try:
                    async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
                        resp = await client.get(url)
                        resp.raise_for_status()
                        scheme = _infer_scheme(name)
                        proxies = _parse_plain_text(resp.text, scheme, name)
                        logger.info(f"[{name}] fetched {len(proxies)} proxies")
                        return proxies
                except Exception as e:
                    errors.append(f"[{name}] {e}")
                    return []

        tasks = [fetch_one(name, url) for name, url in PLAIN_TEXT_SOURCES]
        results = await asyncio.gather(*tasks)

        for proxy_list in results:
            for proxy in proxy_list:
                key = proxy.key
                if key not in seen:
                    seen.add(key)
                    all_proxies.append(proxy)

        elapsed = time.monotonic() - start
        logger.info(f"FreeProxyListScraper: {len(all_proxies)} unique proxies from {len(PLAIN_TEXT_SOURCES)} sources in {elapsed:.1f}s")
        return ScrapeResult(source=self.name, proxies=all_proxies, errors=errors, elapsed_seconds=elapsed)
