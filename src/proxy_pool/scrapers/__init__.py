"""Abstract base scraper for the multi-source proxy aggregation framework."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..domain.proxy import ProxyEndpoint

logger = logging.getLogger("proxy_pool.scrapers")


@dataclass
class ScrapeResult:
    source: str
    proxies: list[ProxyEndpoint]
    errors: list[str]
    elapsed_seconds: float = 0.0

    @property
    def count(self) -> int:
        return len(self.proxies)


class BaseScraper(ABC):
    """Base class for all proxy scrapers. Inspired by aggregator's plugin architecture."""

    name: str = "base"

    @abstractmethod
    async def scrape(self) -> ScrapeResult:
        """Scrape proxy endpoints from this source."""
        ...

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name}>"
