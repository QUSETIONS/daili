"""Scraper orchestrator — coordinates all scrapers and deduplicates results.

Inspired by aggregator's multi-source pipeline.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

from ..domain.proxy import ProxyEndpoint
from . import BaseScraper, ScrapeResult
from .free_proxy_list import FreeProxyListScraper
from .subscription import SubscriptionScraper

logger = logging.getLogger("proxy_pool.scrapers.aggregator")


@dataclass
class AggregatedResult:
    """Combined result from all scrapers."""
    proxies: list[ProxyEndpoint]
    total_raw: int  # Before dedup
    source_counts: dict[str, int]
    errors: list[str]
    elapsed_seconds: float

    @property
    def total(self) -> int:
        return len(self.proxies)


class ProxyAggregator:
    """Orchestrates all scrapers, deduplicates, and produces unified proxy list.

    Usage:
        aggregator = ProxyAggregator()
        result = await aggregator.run()
        # result.proxies contains all unique ProxyEndpoints
    """

    def __init__(self) -> None:
        self._scrapers: list[BaseScraper] = []
        # Register default scrapers
        self._scrapers.append(FreeProxyListScraper())
        self._scrapers.append(SubscriptionScraper())

    def add_scraper(self, scraper: BaseScraper) -> None:
        """Register an additional scraper."""
        self._scrapers.append(scraper)

    async def run(self) -> AggregatedResult:
        """Run all scrapers concurrently and merge results."""
        start = time.monotonic()
        logger.info(f"Starting aggregation with {len(self._scrapers)} scrapers")

        # Run all scrapers concurrently
        tasks = [s.scrape() for s in self._scrapers]
        results: list[ScrapeResult] = await asyncio.gather(*tasks, return_exceptions=False)

        # Merge and deduplicate
        all_proxies: list[ProxyEndpoint] = []
        seen: set[str] = set()
        source_counts: dict[str, int] = {}
        all_errors: list[str] = []
        total_raw = 0

        for result in results:
            if isinstance(result, Exception):
                all_errors.append(str(result))
                continue
            source_counts[result.source] = result.count
            total_raw += result.count
            all_errors.extend(result.errors)
            for proxy in result.proxies:
                key = proxy.key
                if key not in seen:
                    seen.add(key)
                    all_proxies.append(proxy)

        elapsed = time.monotonic() - start
        logger.info(
            f"Aggregation complete: {len(all_proxies)} unique / {total_raw} raw "
            f"from {len(self._scrapers)} scrapers in {elapsed:.1f}s"
        )

        return AggregatedResult(
            proxies=all_proxies,
            total_raw=total_raw,
            source_counts=source_counts,
            errors=all_errors,
            elapsed_seconds=elapsed,
        )


async def run_aggregation() -> AggregatedResult:
    """Convenience function to run the default aggregation pipeline."""
    aggregator = ProxyAggregator()
    return await aggregator.run()
