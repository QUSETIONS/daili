from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape

from .application.service import ProxyPoolService
from .domain.proxy import ProxyRecord, ProxyStatus


@dataclass(frozen=True, slots=True)
class MonitoringSnapshot:
    generated_at: datetime
    total: int
    statuses: dict[str, int]
    available_ratio: float
    average_score: float
    failure_rate: float
    records: tuple[ProxyRecord, ...]


def build_snapshot(service: ProxyPoolService) -> MonitoringSnapshot:
    records = tuple(service.list_all())
    statuses = service.stats()
    total = statuses.get("total", 0)
    available = statuses.get(ProxyStatus.AVAILABLE.value, 0)
    failed = statuses.get(ProxyStatus.BLACKLISTED.value, 0)
    average_score = _average_score(records)
    failure_rate = (failed / total) if total else 0.0
    available_ratio = (available / total) if total else 0.0

    return MonitoringSnapshot(
        generated_at=datetime.now(timezone.utc),
        total=total,
        statuses=statuses,
        available_ratio=available_ratio,
        average_score=average_score,
        failure_rate=failure_rate,
        records=records,
    )


def render_prometheus(snapshot: MonitoringSnapshot) -> str:
    lines = [
        "# HELP proxy_pool_proxies_total Total proxies tracked by the pool",
        "# TYPE proxy_pool_proxies_total gauge",
        f"proxy_pool_proxies_total {snapshot.total}",
        "# HELP proxy_pool_proxies_available Total available proxies",
        "# TYPE proxy_pool_proxies_available gauge",
        f"proxy_pool_proxies_available {snapshot.statuses.get(ProxyStatus.AVAILABLE.value, 0)}",
        "# HELP proxy_pool_proxies_blacklisted Total blacklisted proxies",
        "# TYPE proxy_pool_proxies_blacklisted gauge",
        f"proxy_pool_proxies_blacklisted {snapshot.statuses.get(ProxyStatus.BLACKLISTED.value, 0)}",
        "# HELP proxy_pool_available_ratio Share of available proxies in the pool",
        "# TYPE proxy_pool_available_ratio gauge",
        f"proxy_pool_available_ratio {snapshot.available_ratio:.4f}",
        "# HELP proxy_pool_failure_rate Share of blacklisted proxies in the pool",
        "# TYPE proxy_pool_failure_rate gauge",
        f"proxy_pool_failure_rate {snapshot.failure_rate:.4f}",
        "# HELP proxy_pool_average_score Average proxy score",
        "# TYPE proxy_pool_average_score gauge",
        f"proxy_pool_average_score {snapshot.average_score:.4f}",
    ]

    for status, count in sorted(snapshot.statuses.items()):
        if status == "total":
            continue
        lines.extend(
            [
                f'# HELP proxy_pool_status_total Number of proxies with status="{status}"',
                "# TYPE proxy_pool_status_total gauge",
                f'proxy_pool_status_total{{status="{status}"}} {count}',
            ]
        )

    return "\n".join(lines) + "\n"


def render_dashboard_html(snapshot: MonitoringSnapshot) -> str:
    rows = "\n".join(
        f"<tr><td>{escape(status)}</td><td>{count}</td></tr>"
        for status, count in sorted(snapshot.statuses.items())
        if status != "total"
    )
    table_rows = "\n".join(
        f"<tr><td>{escape(record.endpoint.as_url())}</td><td>{escape(record.status.value)}</td><td>{record.score:.2f}</td><td>{record.failure_count}</td></tr>"
        for record in snapshot.records
    )

    return f"""
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Proxy Pool Dashboard</title>
    <style>
      body {{
        font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        margin: 0;
        background: #0f172a;
        color: #e2e8f0;
      }}
      .shell {{
        max-width: 1100px;
        margin: 0 auto;
        padding: 32px;
      }}
      .cards {{
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
        gap: 16px;
        margin: 24px 0;
      }}
      .card {{
        background: rgba(15, 23, 42, 0.82);
        border: 1px solid rgba(148, 163, 184, 0.2);
        border-radius: 16px;
        padding: 18px;
      }}
      .card strong {{
        display: block;
        font-size: 28px;
        margin-top: 8px;
      }}
      table {{
        width: 100%;
        border-collapse: collapse;
        background: rgba(15, 23, 42, 0.82);
        border: 1px solid rgba(148, 163, 184, 0.2);
        border-radius: 16px;
        overflow: hidden;
      }}
      th, td {{
        text-align: left;
        padding: 12px 14px;
        border-bottom: 1px solid rgba(148, 163, 184, 0.12);
      }}
      th {{
        color: #94a3b8;
        font-size: 12px;
        text-transform: uppercase;
        letter-spacing: 0.08em;
      }}
      .muted {{ color: #94a3b8; }}
      h1 {{ margin-bottom: 6px; }}
    </style>
  </head>
  <body>
    <div class="shell">
      <p class="muted">Generated at {escape(snapshot.generated_at.isoformat())}</p>
      <h1>Proxy Pool Dashboard</h1>
      <p class="muted">A compact readout of current health, balance, and risk.</p>
      <div class="cards">
        <div class="card"><span>Total</span><strong>{snapshot.total}</strong></div>
        <div class="card"><span>Available</span><strong>{snapshot.statuses.get(ProxyStatus.AVAILABLE.value, 0)}</strong></div>
        <div class="card"><span>Blacklisted</span><strong>{snapshot.statuses.get(ProxyStatus.BLACKLISTED.value, 0)}</strong></div>
        <div class="card"><span>Available Ratio</span><strong>{snapshot.available_ratio:.1%}</strong></div>
        <div class="card"><span>Average Score</span><strong>{snapshot.average_score:.2f}</strong></div>
        <div class="card"><span>Failure Rate</span><strong>{snapshot.failure_rate:.1%}</strong></div>
      </div>
      <h2>Status Summary</h2>
      <table>
        <thead><tr><th>Status</th><th>Count</th></tr></thead>
        <tbody>
          {rows}
        </tbody>
      </table>
      <h2 style="margin-top: 28px;">Tracked Records</h2>
      <table>
        <thead><tr><th>Endpoint</th><th>Status</th><th>Score</th><th>Failures</th></tr></thead>
        <tbody>
          {table_rows}
        </tbody>
      </table>
    </div>
  </body>
</html>
"""


def _average_score(records: tuple[ProxyRecord, ...]) -> float:
    if not records:
        return 0.0
    return sum(record.score for record in records) / len(records)

