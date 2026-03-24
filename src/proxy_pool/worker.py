"""Enhanced worker — integrates multi-source scrapers with verification pipeline.

Worker loop:
1. Run aggregator (scrape free proxies + subscriptions)
2. Ingest into pool
3. Verify pending proxies
4. Probe circuit-open proxies for recovery
5. Recycle blacklisted proxies
6. Cleanup expired leases
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from threading import Event
from typing import Callable

from .application.service import ProxyPoolService
from .application.ports import ProxySource
from .infrastructure.geoip import lookup_country

logger = logging.getLogger("proxy_pool.worker")


@dataclass(frozen=True, slots=True)
class WorkerRunSummary:
    scraped: int
    ingested: int
    verified: int
    recovered: int
    recycled: int
    leases_cleaned: int


@dataclass(slots=True)
class ProxyPoolWorker:
    service: ProxyPoolService
    source: ProxySource | None = None
    enable_scrapers: bool = True
    enable_geoip: bool = True

    def run_once(self) -> WorkerRunSummary:
        scraped = 0
        ingested = 0

        # Phase 1: Run multi-source scrapers
        if self.enable_scrapers:
            try:
                from .scrapers.aggregator import ProxyAggregator
                aggregator = ProxyAggregator()
                result = asyncio.get_event_loop().run_until_complete(aggregator.run())
                scraped = result.total
                ingested = self.service.ingest(result.proxies, source="aggregator")
                logger.info(f"Scraped {scraped} → Ingested {ingested}")
            except RuntimeError:
                # No event loop — create one
                loop = asyncio.new_event_loop()
                try:
                    from .scrapers.aggregator import ProxyAggregator
                    aggregator = ProxyAggregator()
                    result = loop.run_until_complete(aggregator.run())
                    scraped = result.total
                    ingested = self.service.ingest(result.proxies, source="aggregator")
                    logger.info(f"Scraped {scraped} → Ingested {ingested}")
                finally:
                    loop.close()
            except Exception as e:
                logger.error(f"Scraper failed: {e}")

        # Phase 1.5: Ingest from legacy source (if configured)
        if self.source:
            try:
                endpoints = list(self.source.collect())
                ingested += self.service.ingest(endpoints, source="legacy")
            except Exception as e:
                logger.error(f"Legacy source failed: {e}")

        # Phase 2: Verify pending proxies
        verified = self.service.verify_pending()

        # Phase 2.5: GeoIP label newly available proxies
        if self.enable_geoip:
            self._apply_geoip_labels()

        # Phase 3: Probe circuit-open for recovery
        recovered = self.service.probe_circuit_open(limit=50)

        # Phase 4: Recycle blacklisted
        recycled = self.service.recycle_blacklisted(cooldown_seconds=600.0)

        # Phase 5: Cleanup expired leases
        leases_cleaned = self.service.sticky_router.cleanup_expired()

        logger.info(
            f"Worker cycle: scraped={scraped} ingested={ingested} verified={verified} "
            f"recovered={recovered} recycled={recycled} leases_cleaned={leases_cleaned}"
        )

        return WorkerRunSummary(
            scraped=scraped, ingested=ingested, verified=verified,
            recovered=recovered, recycled=recycled, leases_cleaned=leases_cleaned,
        )

    def _apply_geoip_labels(self) -> None:
        """Apply GeoIP labels to proxies with known egress IPs but no region."""
        from .domain.proxy import ProxyRecord, ProxyStatus
        try:
            records = self.service.repository.list_by_status(ProxyStatus.AVAILABLE)
            updated = 0
            for record in records:
                if record.egress_ip and not record.region:
                    region = lookup_country(record.egress_ip)
                    if region:
                        labeled = ProxyRecord(
                            endpoint=record.endpoint, status=record.status,
                            score=record.score, failure_count=record.failure_count,
                            last_checked_at=record.last_checked_at, last_error=record.last_error,
                            egress_ip=record.egress_ip, region=region,
                            tags=record.tags, avg_latency_ms=record.avg_latency_ms,
                            lease_count=record.lease_count,
                            circuit_open_since=record.circuit_open_since,
                            source=record.source,
                        )
                        self.service.repository.upsert(labeled)
                        updated += 1
            if updated:
                logger.info(f"GeoIP: labeled {updated} proxies with region")
        except Exception as e:
            logger.debug(f"GeoIP labeling error: {e}")


@dataclass(slots=True)
class ProxyPoolScheduler:
    worker: ProxyPoolWorker
    interval_seconds: float = 60.0
    sleeper: Callable[[float], None] = time.sleep

    def run_iterations(self, iterations: int) -> int:
        if iterations <= 0:
            return 0
        for index in range(iterations):
            self.worker.run_once()
            if index < iterations - 1:
                self.sleeper(self.interval_seconds)
        return iterations

    def run_forever(self, stop_event: Event | None = None) -> int:
        event = stop_event or Event()
        runs = 0
        while not event.is_set():
            try:
                self.worker.run_once()
            except Exception as e:
                logger.error(f"Worker iteration failed: {e}")
            runs += 1
            if event.wait(self.interval_seconds):
                break
        return runs
