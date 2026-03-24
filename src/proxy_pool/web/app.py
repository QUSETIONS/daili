"""Enhanced web API — adds Platform management, P2C acquire, and scraper endpoints.

New endpoints:
- /api/v1/platforms — CRUD for platforms
- /api/v1/acquire — P2C proxy acquisition with sticky sessions
- /api/v1/scrape — Trigger scraper run
- /api/v1/circuit-open — View/probe circuit-open proxies
- /api/v1/subscriptions — Subscription management
"""

from __future__ import annotations

from typing import Any

from ..application.service import ProxyPoolService
from ..config import Settings, load_settings
from ..domain.platform import Platform
from ..domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus, VerificationResult
from ..domain.routing import RoutingStrategy
from ..infrastructure.memory_repository import MemoryProxyRepository
from ..monitoring import build_snapshot, render_dashboard_html, render_prometheus
from ..runtime import build_service, build_worker

try:
    from fastapi import FastAPI, HTTPException, Query
except ImportError:  # pragma: no cover
    FastAPI = None

    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: str) -> None:
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    def Query(*a, **kw):
        return None


class AlwaysHealthyVerifier:
    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult:
        return VerificationResult(healthy=True, score=1.0)


def build_demo_service() -> ProxyPoolService:
    return ProxyPoolService(
        repository=MemoryProxyRepository(),
        verifier=AlwaysHealthyVerifier(),
        settings=Settings(),
    )


def create_app(
    service: ProxyPoolService | None = None,
    worker: Any | None = None,
    settings: Settings | None = None,
) -> Any:
    if FastAPI is None:
        raise RuntimeError("Install the 'api' extra to use the FastAPI app")

    resolved_settings = settings or load_settings()
    pool = service or build_service(resolved_settings)
    proxy_worker = worker or build_worker(resolved_settings, service=pool)

    app = FastAPI(title="ProxyPool Pro", version="0.2.0",
                  description="High-quality proxy pool — Resin+PoolX+aggregator+easy_proxies")

    # ═══════════════════════════════════════════
    # System endpoints
    # ═══════════════════════════════════════════

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/stats")
    def stats() -> dict[str, int]:
        return pool.stats()

    @app.get("/metrics")
    def metrics() -> Any:
        snapshot = build_snapshot(pool)
        return _plain_text(render_prometheus(snapshot))

    @app.get("/dashboard")
    def dashboard() -> Any:
        snapshot = build_snapshot(pool)
        return _html(render_dashboard_html(snapshot))

    # ═══════════════════════════════════════════
    # Proxy CRUD
    # ═══════════════════════════════════════════

    @app.get("/proxies")
    def list_proxies(
        status: str | None = None,
        region: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, object]:
        records = pool.list_all()
        if status:
            records = [r for r in records if r.status.value == status]
        if region:
            records = [r for r in records if (r.region or "").lower() == region.lower()]
        total = len(records)
        records = records[offset:offset + limit]
        return {"items": [_serialize_record(r) for r in records], "total": total}

    @app.post("/proxies/ingest")
    def ingest(payload: list[dict[str, object]]) -> dict[str, int]:
        endpoints = [
            ProxyEndpoint(
                scheme=str(item["scheme"]),
                host=str(item["host"]),
                port=int(item["port"]),
                username=item.get("username") if item.get("username") is not None else None,
                password=item.get("password") if item.get("password") is not None else None,
                region=item.get("region") if item.get("region") is not None else None,
            )
            for item in payload
        ]
        return {"ingested": pool.ingest(endpoints), "total": len(pool.list_all())}

    @app.post("/proxies/verify")
    def verify() -> dict[str, object]:
        verified = pool.verify_pending()
        return {"verified": verified, "stats": pool.stats()}

    @app.post("/proxies/{proxy_key}/blacklist")
    def blacklist(proxy_key: str, reason: str = "manual") -> dict[str, object]:
        record = pool.blacklist(proxy_key, reason)
        if record is None:
            raise HTTPException(status_code=404, detail="proxy not found")
        return _serialize_record(record)

    # ═══════════════════════════════════════════
    # P2C Acquire (from Resin)
    # ═══════════════════════════════════════════

    @app.get("/acquire")
    def acquire(
        platform_id: str | None = None,
        account: str | None = None,
        region: str | None = None,
    ) -> dict[str, object]:
        """P2C proxy acquisition with optional sticky session."""
        record = pool.acquire(platform_id=platform_id, account=account, region=region)
        if record is None:
            raise HTTPException(status_code=404, detail="no available proxies")
        return _serialize_record(record)

    @app.post("/release/{proxy_key}")
    def release(proxy_key: str) -> dict[str, object]:
        record = pool.release(proxy_key)
        if record is None:
            raise HTTPException(status_code=404, detail="proxy not found")
        return _serialize_record(record)

    # ═══════════════════════════════════════════
    # Platform management (from Resin + PoolX)
    # ═══════════════════════════════════════════

    @app.get("/api/v1/platforms")
    def list_platforms() -> dict[str, list[dict[str, object]]]:
        platforms = pool.list_platforms()
        return {"items": [_serialize_platform(p) for p in platforms]}

    @app.post("/api/v1/platforms")
    def create_platform(payload: dict[str, object]) -> dict[str, object]:
        p = Platform(
            name=str(payload.get("name", "New Platform")),
            tag_filters=list(payload.get("tag_filters", [])),
            region_filters=[str(r).lower() for r in payload.get("region_filters", [])],
            sticky_ttl_seconds=float(payload.get("sticky_ttl_seconds", 600)),
            routing_strategy=RoutingStrategy(payload.get("routing_strategy", "balanced")),
            description=str(payload.get("description", "")),
        )
        pool.add_platform(p)
        return _serialize_platform(p)

    @app.delete("/api/v1/platforms/{platform_id}")
    def delete_platform(platform_id: str) -> dict[str, str]:
        if not pool.remove_platform(platform_id):
            raise HTTPException(status_code=404, detail="platform not found or cannot delete default")
        return {"status": "deleted"}

    @app.get("/api/v1/platforms/{platform_id}/nodes")
    def platform_nodes(platform_id: str) -> dict[str, object]:
        nodes = pool.get_platform_nodes(platform_id)
        return {"items": [_serialize_record(r) for r in nodes], "total": len(nodes)}

    # ═══════════════════════════════════════════
    # Circuit breaker (from Resin)
    # ═══════════════════════════════════════════

    @app.get("/api/v1/circuit-open")
    def list_circuit_open() -> dict[str, object]:
        fused = pool.repository.list_by_status(ProxyStatus.CIRCUIT_OPEN)
        return {"items": [_serialize_record(r) for r in fused], "total": len(fused)}

    @app.post("/api/v1/circuit-open/probe")
    def probe_circuit_open(limit: int = 50) -> dict[str, int]:
        recovered = pool.probe_circuit_open(limit=limit)
        return {"probed": limit, "recovered": recovered}

    # ═══════════════════════════════════════════
    # Scraper + Worker (from aggregator)
    # ═══════════════════════════════════════════

    @app.post("/api/v1/scrape")
    def trigger_scrape() -> dict[str, object]:
        result = proxy_worker.run_once()
        return {
            "scraped": result.scraped,
            "ingested": result.ingested,
            "verified": result.verified,
            "recovered": result.recovered,
            "stats": pool.stats(),
        }

    @app.post("/worker/run-once")
    def run_worker_once() -> dict[str, object]:
        result = proxy_worker.run_once()
        return {
            "scraped": result.scraped,
            "ingested": result.ingested,
            "verified": result.verified,
            "recovered": result.recovered,
        }

    # ═══════════════════════════════════════════
    # Leases (sticky session info)
    # ═══════════════════════════════════════════

    @app.get("/api/v1/leases")
    def list_leases(platform_id: str | None = None) -> dict[str, object]:
        leases = pool.sticky_router.get_active_leases(platform_id)
        return {
            "items": [
                {
                    "id": l.id,
                    "platform_id": l.platform_id,
                    "account": l.account,
                    "proxy_key": l.proxy_key,
                    "egress_ip": l.egress_ip,
                    "expires_at": l.expires_at.isoformat(),
                    "last_accessed": l.last_accessed.isoformat(),
                }
                for l in leases
            ],
            "total": len(leases),
        }

    # ═══════════════════════════════════════════
    # Golden tier (existing, kept for backward compat)
    # ═══════════════════════════════════════════

    @app.get("/proxies/golden")
    def list_golden() -> dict[str, object]:
        golden = pool.repository.list_by_status(ProxyStatus.GOLDEN)
        leased = pool.repository.list_by_status(ProxyStatus.LEASED)
        return {
            "golden_count": len(golden), "leased_count": len(leased),
            "golden": [_serialize_record(r) for r in golden],
            "leased": [_serialize_record(r) for r in leased],
        }

    @app.post("/proxies/golden/promote")
    def promote_golden() -> dict[str, object]:
        promoted = pool.promote_to_golden()
        golden = pool.repository.list_by_status(ProxyStatus.GOLDEN)
        return {"promoted": promoted, "total_golden": len(golden)}

    @app.post("/proxies/golden/lease")
    def lease_golden(region: str | None = None) -> dict[str, object]:
        record = pool.lease_golden(region=region)
        if record is None:
            raise HTTPException(status_code=404, detail="no golden proxies")
        return _serialize_record(record)

    @app.post("/proxies/golden/release")
    def release_golden(proxy_key: str) -> dict[str, object]:
        record = pool.release_golden(proxy_key)
        if record is None:
            raise HTTPException(status_code=404, detail="not found")
        return _serialize_record(record)

    return app


# ─── Serializers ───

def _serialize_record(record: ProxyRecord) -> dict[str, object]:
    return {
        "endpoint": record.endpoint.as_url(),
        "region": record.region or record.endpoint.region,
        "status": record.status.value,
        "score": record.score,
        "failure_count": record.failure_count,
        "egress_ip": record.egress_ip,
        "avg_latency_ms": record.avg_latency_ms,
        "source": record.source,
        "tags": list(record.tags) if record.tags else [],
        "last_checked_at": record.last_checked_at.isoformat() if record.last_checked_at else None,
        "last_error": record.last_error,
    }


def _serialize_platform(p: Platform) -> dict[str, object]:
    return {
        "id": p.id,
        "name": p.name,
        "tag_filters": p.tag_filters,
        "region_filters": p.region_filters,
        "sticky_ttl_seconds": p.sticky_ttl_seconds,
        "routing_strategy": p.routing_strategy.value,
        "listen_port": p.listen_port,
        "description": p.description,
        "enabled": p.enabled,
    }


def _plain_text(content: str) -> Any:
    try:
        from fastapi.responses import PlainTextResponse
    except ImportError:
        return content
    return PlainTextResponse(content, media_type="text/plain; version=0.0.4; charset=utf-8")


def _html(content: str) -> Any:
    try:
        from fastapi.responses import HTMLResponse
    except ImportError:
        return content
    return HTMLResponse(content)
