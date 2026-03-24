"""GeoIP service — auto-labels proxy egress IPs with country/region.

Inspired by easy_proxies' MaxMind GeoIP integration.
Uses maxminddb for lookups. Downloads GeoLite2-Country.mmdb on first run.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger("proxy_pool.infrastructure.geoip")

_GEOIP_DB_PATH = os.environ.get(
    "GEOIP_DB_PATH",
    str(Path(__file__).parent.parent.parent.parent / "data" / "GeoLite2-Country.mmdb"),
)

_reader: Any = None


def _get_reader() -> Any:
    """Lazy-load the GeoIP database reader."""
    global _reader
    if _reader is not None:
        return _reader

    db_path = Path(_GEOIP_DB_PATH)
    if not db_path.exists():
        logger.warning(
            f"GeoIP database not found at {db_path}. "
            "Download GeoLite2-Country.mmdb from MaxMind (free account) and place it there. "
            "Region labeling will be disabled."
        )
        return None

    try:
        import maxminddb
        _reader = maxminddb.open_database(str(db_path))
        logger.info(f"GeoIP database loaded from {db_path}")
        return _reader
    except ImportError:
        logger.warning("maxminddb not installed. Run: pip install maxminddb")
        return None
    except Exception as e:
        logger.warning(f"Failed to load GeoIP database: {e}")
        return None


def lookup_country(ip: str) -> str | None:
    """Look up the country code for an IP address.

    Returns ISO 3166-1 alpha-2 code (lowercase), e.g., 'us', 'hk', 'jp'.
    Returns None if lookup fails.
    """
    reader = _get_reader()
    if reader is None:
        return None

    try:
        result = reader.get(ip)
        if result and "country" in result:
            return result["country"].get("iso_code", "").lower() or None
        if result and "registered_country" in result:
            return result["registered_country"].get("iso_code", "").lower() or None
    except Exception as e:
        logger.debug(f"GeoIP lookup failed for {ip}: {e}")

    return None


def lookup_batch(ips: list[str]) -> dict[str, str | None]:
    """Batch lookup country codes for multiple IPs."""
    return {ip: lookup_country(ip) for ip in ips}
