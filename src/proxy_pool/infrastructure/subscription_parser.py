"""Subscription parser — converts Clash/V2Ray/SingBox formats to ProxyEndpoint.

Inspired by aggregator's format conversion and Resin's subscription management.
"""

from __future__ import annotations

import base64
import json
import logging
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import yaml

from ..domain.proxy import ProxyEndpoint

logger = logging.getLogger("proxy_pool.infrastructure.subscription_parser")


def parse_subscription(content: str, format_hint: str = "auto") -> list[ProxyEndpoint]:
    """Parse subscription content into ProxyEndpoints.

    Supports: Clash YAML, V2Ray base64, SingBox JSON, plain text (IP:PORT).
    """
    content = content.strip()
    if not content:
        return []

    if format_hint == "auto":
        format_hint = _detect_format(content)

    if format_hint == "clash":
        return _parse_clash(content)
    elif format_hint == "v2ray":
        return _parse_v2ray_base64(content)
    elif format_hint == "singbox":
        return _parse_singbox(content)
    elif format_hint == "plain":
        return _parse_plain(content)
    else:
        # Try all formats
        for parser in [_parse_clash, _parse_v2ray_base64, _parse_singbox, _parse_plain]:
            try:
                result = parser(content)
                if result:
                    return result
            except Exception:
                continue
        return []


def _detect_format(content: str) -> str:
    """Auto-detect subscription format."""
    stripped = content.strip()

    # Check YAML (Clash)
    if stripped.startswith("proxies:") or "proxies:" in stripped[:500]:
        return "clash"

    # Check JSON (SingBox)
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict) and "outbounds" in data:
                return "singbox"
            if isinstance(data, list):
                return "singbox"
        except json.JSONDecodeError:
            pass

    # Check Base64 (V2Ray)
    try:
        decoded = base64.b64decode(stripped + "==").decode("utf-8", errors="ignore")
        if any(decoded.startswith(p) for p in ["vmess://", "vless://", "trojan://", "ss://", "ssr://"]):
            return "v2ray"
        if "\n" in decoded and any(p in decoded for p in ["vmess://", "vless://", "trojan://", "ss://"]):
            return "v2ray"
    except Exception:
        pass

    # Check URI lines
    if any(stripped.startswith(p) for p in ["vmess://", "vless://", "trojan://", "ss://", "ssr://", "hysteria2://", "hy2://"]):
        return "v2ray"

    # Default to plain text
    return "plain"


# ─── Clash YAML Parser ───
def _parse_clash(content: str) -> list[ProxyEndpoint]:
    """Parse Clash YAML config proxies section."""
    try:
        data = yaml.safe_load(content)
    except Exception as e:
        logger.warning(f"Clash YAML parse error: {e}")
        return []

    if not isinstance(data, dict) or "proxies" not in data:
        return []

    results: list[ProxyEndpoint] = []
    for proxy in data["proxies"]:
        if not isinstance(proxy, dict):
            continue
        try:
            ptype = proxy.get("type", "").lower()
            server = proxy.get("server", "")
            port = int(proxy.get("port", 0))
            if not server or port < 1:
                continue

            # Map Clash proxy type to scheme
            scheme_map = {
                "ss": "socks5", "shadowsocks": "socks5",
                "socks5": "socks5", "http": "http",
                "vmess": "http", "vless": "http",
                "trojan": "http", "hysteria2": "http", "hy2": "http",
            }
            scheme = scheme_map.get(ptype, "http")
            username = proxy.get("username")
            password = proxy.get("password") or proxy.get("uuid")

            results.append(ProxyEndpoint(
                scheme=scheme, host=server, port=port,
                username=username, password=password,
            ))
        except Exception:
            continue

    logger.info(f"Clash parser: {len(results)} proxies parsed")
    return results


# ─── V2Ray Base64 / URI Parser ───
def _parse_v2ray_base64(content: str) -> list[ProxyEndpoint]:
    """Parse V2Ray subscription (base64 encoded or raw URI lines)."""
    # Try base64 decode first
    decoded = content
    try:
        # Add padding
        padded = content.strip() + "=" * (4 - len(content.strip()) % 4)
        decoded = base64.b64decode(padded).decode("utf-8", errors="ignore")
    except Exception:
        pass  # Might already be plain text URIs

    results: list[ProxyEndpoint] = []
    for line in decoded.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        proxy = _parse_proxy_uri(line)
        if proxy:
            results.append(proxy)

    logger.info(f"V2Ray parser: {len(results)} proxies parsed")
    return results


def _parse_proxy_uri(uri: str) -> ProxyEndpoint | None:
    """Parse a single proxy URI (vmess://, vless://, trojan://, ss://, etc.)."""
    try:
        if uri.startswith("vmess://"):
            return _parse_vmess(uri)
        elif uri.startswith("vless://"):
            return _parse_vless(uri)
        elif uri.startswith("trojan://"):
            return _parse_trojan(uri)
        elif uri.startswith("ss://"):
            return _parse_shadowsocks(uri)
        elif uri.startswith("socks5://") or uri.startswith("socks://"):
            return _parse_socks(uri)
        elif uri.startswith("http://") or uri.startswith("https://"):
            return _parse_http_proxy(uri)
        elif uri.startswith("hysteria2://") or uri.startswith("hy2://"):
            return _parse_hysteria2(uri)
    except Exception as e:
        logger.debug(f"Failed to parse URI {uri[:50]}: {e}")
    return None


def _parse_vmess(uri: str) -> ProxyEndpoint | None:
    """Parse vmess:// URI (base64 JSON)."""
    payload = uri[len("vmess://"):]
    try:
        padded = payload + "=" * (4 - len(payload) % 4)
        data = json.loads(base64.b64decode(padded).decode("utf-8"))
        server = data.get("add", "")
        port = int(data.get("port", 0))
        uid = data.get("id", "")
        if server and port > 0:
            return ProxyEndpoint(scheme="http", host=server, port=port, username=uid)
    except Exception:
        pass
    return None


def _parse_vless(uri: str) -> ProxyEndpoint | None:
    parsed = urlparse(uri)
    if parsed.hostname and parsed.port:
        return ProxyEndpoint(
            scheme="http", host=parsed.hostname, port=parsed.port,
            username=parsed.username,
        )
    return None


def _parse_trojan(uri: str) -> ProxyEndpoint | None:
    parsed = urlparse(uri)
    if parsed.hostname and parsed.port:
        return ProxyEndpoint(
            scheme="http", host=parsed.hostname, port=parsed.port,
            username=parsed.username,
        )
    return None


def _parse_shadowsocks(uri: str) -> ProxyEndpoint | None:
    """Parse ss:// URI."""
    payload = uri[len("ss://"):]
    # Remove fragment
    if "#" in payload:
        payload = payload[:payload.index("#")]
    # Try base64(method:password)@host:port
    if "@" in payload:
        encoded, hostport = payload.rsplit("@", 1)
        try:
            decoded = base64.b64decode(encoded + "==").decode("utf-8", errors="ignore")
        except Exception:
            decoded = encoded
        parts = hostport.split(":")
        if len(parts) >= 2:
            return ProxyEndpoint(scheme="socks5", host=parts[0], port=int(parts[1]))
    else:
        # Fully base64 encoded
        try:
            decoded = base64.b64decode(payload + "==").decode("utf-8", errors="ignore")
            # method:password@host:port
            if "@" in decoded:
                _, hostport = decoded.rsplit("@", 1)
                parts = hostport.split(":")
                if len(parts) >= 2:
                    return ProxyEndpoint(scheme="socks5", host=parts[0], port=int(parts[1]))
        except Exception:
            pass
    return None


def _parse_socks(uri: str) -> ProxyEndpoint | None:
    parsed = urlparse(uri)
    if parsed.hostname and parsed.port:
        return ProxyEndpoint(
            scheme="socks5", host=parsed.hostname, port=parsed.port,
            username=parsed.username, password=parsed.password,
        )
    return None


def _parse_http_proxy(uri: str) -> ProxyEndpoint | None:
    parsed = urlparse(uri)
    if parsed.hostname and parsed.port:
        return ProxyEndpoint(
            scheme="http", host=parsed.hostname, port=parsed.port,
            username=parsed.username, password=parsed.password,
        )
    return None


def _parse_hysteria2(uri: str) -> ProxyEndpoint | None:
    parsed = urlparse(uri)
    if parsed.hostname and parsed.port:
        return ProxyEndpoint(
            scheme="http", host=parsed.hostname, port=parsed.port,
            username=parsed.username,
        )
    return None


# ─── SingBox JSON Parser ───
def _parse_singbox(content: str) -> list[ProxyEndpoint]:
    """Parse SingBox JSON config."""
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return []

    outbounds: list[dict[str, Any]] = []
    if isinstance(data, dict):
        outbounds = data.get("outbounds", [])
    elif isinstance(data, list):
        outbounds = data

    results: list[ProxyEndpoint] = []
    for ob in outbounds:
        if not isinstance(ob, dict):
            continue
        ob_type = ob.get("type", "")
        server = ob.get("server", "")
        port = ob.get("server_port", 0)
        if not server or not port:
            continue

        scheme_map = {
            "socks": "socks5", "http": "http",
            "shadowsocks": "socks5", "vmess": "http",
            "trojan": "http", "vless": "http",
            "hysteria2": "http", "wireguard": "http",
        }
        scheme = scheme_map.get(ob_type, "http")
        results.append(ProxyEndpoint(scheme=scheme, host=server, port=int(port)))

    logger.info(f"SingBox parser: {len(results)} proxies parsed")
    return results


# ─── Plain text parser ───
def _parse_plain(content: str) -> list[ProxyEndpoint]:
    """Parse plain text IP:PORT lines."""
    results: list[ProxyEndpoint] = []
    for line in content.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # Handle scheme://host:port
        if "://" in line:
            proxy = _parse_proxy_uri(line)
            if proxy:
                results.append(proxy)
            continue
        # Handle IP:PORT or IP:PORT:USER:PASS (from Resin format)
        parts = line.split(":")
        if len(parts) >= 2:
            host = parts[0].strip()
            try:
                port = int(parts[1].strip())
            except ValueError:
                continue
            username = parts[2].strip() if len(parts) > 2 else None
            password = parts[3].strip() if len(parts) > 3 else None
            if host and 1 <= port <= 65535:
                results.append(ProxyEndpoint(
                    scheme="http", host=host, port=port,
                    username=username, password=password,
                ))
    return results
