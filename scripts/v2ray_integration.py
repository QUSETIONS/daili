"""
Download mihomo kernel, fetch V2Ray subscriptions, generate config, and start local HTTP proxy.
Also pulls easy_proxies pre-verified nodes.
"""

import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx
import yaml

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
MIHOMO_DIR = DATA_DIR / "mihomo"
MIHOMO_BIN = MIHOMO_DIR / ("mihomo.exe" if sys.platform == "win32" else "mihomo")
MIHOMO_CONFIG = MIHOMO_DIR / "config.yaml"
NODES_FILE = DATA_DIR / "verified_nodes.txt"
GOLDEN_FILE = DATA_DIR / "golden_proxies.txt"

# V2Ray subscription sources (from our existing scraper + more)
SUBSCRIPTIONS = [
    ("mahdibland/V2RayAggregator", "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge_base64.txt"),
    ("peasoft/NoMoreWalls", "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list_raw.txt"),
    ("freefq/free", "https://raw.githubusercontent.com/freefq/free/master/v2"),
    ("mfuu/v2ray", "https://raw.githubusercontent.com/mfuu/v2ray/master/v2ray"),
    ("ermaozi/get_subscribe", "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt"),
    ("barry-far/V2ray-Configs", "https://raw.githubusercontent.com/barry-far/V2ray-Configs/main/All_Configs_Sub.txt"),
]

# easy_proxies style pre-verified sources
EASY_PROXY_SOURCES = [
    # Clash format subscriptions - these tend to have pre-verified nodes
    ("tbbatbb/Proxy", "https://raw.githubusercontent.com/tbbatbb/Proxy/master/dist/clash.config.yaml"),
    ("anaer/Sub", "https://raw.githubusercontent.com/anaer/Sub/main/clash.yaml"),
    ("mlabalern/config", "https://gitlab.com/mlabalern/config/-/raw/master/clash.yaml"),
]

LOCAL_HTTP_PORT = 7890
LOCAL_SOCKS_PORT = 7891
LOCAL_API_PORT = 9090


async def step1_download_mihomo():
    """Download mihomo binary if not present."""
    if MIHOMO_BIN.exists():
        print(f"[OK] mihomo already at {MIHOMO_BIN}")
        return True

    MIHOMO_DIR.mkdir(parents=True, exist_ok=True)

    print("[1] Downloading mihomo kernel...")
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            # Get latest release info
            resp = await client.get("https://api.github.com/repos/MetaCubeX/mihomo/releases/latest")
            data = resp.json()
            tag = data.get("tag_name", "unknown")
            print(f"  Latest version: {tag}")

            # Find the right binary
            arch = platform.machine().lower()
            os_name = sys.platform
            target_name = None

            for asset in data.get("assets", []):
                name = asset["name"].lower()
                if os_name == "win32" and "windows" in name and "amd64" in name and name.endswith(".zip"):
                    target_name = asset["name"]
                    download_url = asset["browser_download_url"]
                    break
                elif os_name == "linux" and "linux" in name and "amd64" in name and name.endswith(".gz"):
                    target_name = asset["name"]
                    download_url = asset["browser_download_url"]
                    break

            if not target_name:
                print("  ERROR: No suitable binary found for this platform")
                return False

            print(f"  Downloading: {target_name}")
            resp = await client.get(download_url)
            zip_path = MIHOMO_DIR / target_name
            zip_path.write_bytes(resp.content)
            print(f"  Downloaded: {len(resp.content) / (1024*1024):.1f} MB")

            # Extract
            if target_name.endswith(".zip"):
                with zipfile.ZipFile(zip_path) as zf:
                    zf.extractall(MIHOMO_DIR)
                # Find the exe
                for f in MIHOMO_DIR.iterdir():
                    if f.name.startswith("mihomo") and f.suffix == ".exe":
                        if f != MIHOMO_BIN:
                            f.rename(MIHOMO_BIN)
                        break
                zip_path.unlink()

            print(f"  [OK] mihomo installed at {MIHOMO_BIN}")
            return True
    except Exception as e:
        print(f"  ERROR: {e}")
        return False


async def step2_fetch_subscriptions():
    """Fetch V2Ray subscriptions and parse nodes."""
    print()
    print("[2] Fetching V2Ray subscriptions...")

    from proxy_pool.infrastructure.subscription_parser import parse_subscription
    from proxy_pool.domain.proxy import ProxyEndpoint

    all_nodes = []
    seen = set()

    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        for name, url in SUBSCRIPTIONS:
            try:
                resp = await client.get(url)
                if resp.status_code == 200:
                    proxies = parse_subscription(resp.text)
                    new_count = 0
                    for p in proxies:
                        key = f"{p.host}:{p.port}"
                        if key not in seen:
                            seen.add(key)
                            all_nodes.append(p)
                            new_count += 1
                    print(f"  [{name}] {new_count} new nodes ({len(proxies)} total)")
                else:
                    print(f"  [{name}] HTTP {resp.status_code}")
            except Exception as e:
                print(f"  [{name}] ERROR: {e}")

    print(f"  Total unique nodes: {len(all_nodes)}")
    return all_nodes


async def step3_fetch_easy_proxies():
    """Fetch pre-verified Clash configs from easy_proxies style sources."""
    print()
    print("[3] Fetching pre-verified Clash configs...")

    from proxy_pool.infrastructure.subscription_parser import parse_subscription

    all_nodes = []
    seen = set()

    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        for name, url in EASY_PROXY_SOURCES:
            try:
                resp = await client.get(url)
                if resp.status_code == 200:
                    proxies = parse_subscription(resp.text, "clash")
                    new_count = 0
                    for p in proxies:
                        key = f"{p.host}:{p.port}"
                        if key not in seen:
                            seen.add(key)
                            all_nodes.append(p)
                            new_count += 1
                    print(f"  [{name}] {new_count} new nodes")
                else:
                    print(f"  [{name}] HTTP {resp.status_code}")
            except Exception as e:
                print(f"  [{name}] ERROR: {e}")

    print(f"  Total pre-verified nodes: {len(all_nodes)}")
    return all_nodes


def step4_generate_mihomo_config(nodes):
    """Generate mihomo YAML config from parsed nodes."""
    print()
    print("[4] Generating mihomo config...")

    proxies = []
    proxy_names = []

    for i, node in enumerate(nodes[:500]):  # Limit to 500 to keep config manageable
        pname = f"proxy-{i:03d}-{node.host}"
        proxy_names.append(pname)
        proxy_entry = {
            "name": pname,
            "type": "http" if node.scheme == "http" else "socks5",
            "server": node.host,
            "port": node.port,
        }
        if node.username:
            proxy_entry["username"] = node.username
        if node.password:
            proxy_entry["password"] = node.password
        proxies.append(proxy_entry)

    config = {
        "mixed-port": LOCAL_HTTP_PORT,
        "socks-port": LOCAL_SOCKS_PORT,
        "external-controller": f"127.0.0.1:{LOCAL_API_PORT}",
        "allow-lan": False,
        "mode": "rule",
        "log-level": "warning",
        "dns": {
            "enable": True,
            "nameserver": ["223.5.5.5", "119.29.29.29"],
            "fallback": ["8.8.8.8", "1.1.1.1"],
        },
        "proxies": proxies,
        "proxy-groups": [
            {
                "name": "auto",
                "type": "url-test",
                "proxies": proxy_names[:100],  # Top 100 for url-test
                "url": "http://cp.cloudflare.com/generate_204",
                "interval": 300,
                "tolerance": 50,
            },
            {
                "name": "proxy-pool",
                "type": "load-balance",
                "proxies": proxy_names,
                "url": "http://cp.cloudflare.com/generate_204",
                "interval": 300,
                "strategy": "round-robin",
            },
        ],
        "rules": [
            "MATCH,proxy-pool",
        ],
    }

    MIHOMO_DIR.mkdir(parents=True, exist_ok=True)
    with open(MIHOMO_CONFIG, "w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, default_flow_style=False)

    print(f"  Config: {MIHOMO_CONFIG}")
    print(f"  Proxies: {len(proxies)} nodes")
    print(f"  Local HTTP: 127.0.0.1:{LOCAL_HTTP_PORT}")
    print(f"  Local SOCKS: 127.0.0.1:{LOCAL_SOCKS_PORT}")
    return config


async def step5_verify_nodes_directly(nodes):
    """Verify nodes by trying to connect through them directly."""
    print()
    print(f"[5] Direct verification of {min(len(nodes), 300)} nodes...")

    alive = []
    sem = asyncio.Semaphore(100)
    tested = 0

    async def test_one(node):
        nonlocal tested
        async with sem:
            tested += 1
            proxy_url = f"{node.scheme}://{node.host}:{node.port}"
            if node.username:
                if node.password:
                    proxy_url = f"{node.scheme}://{node.username}:{node.password}@{node.host}:{node.port}"
                else:
                    proxy_url = f"{node.scheme}://{node.username}@{node.host}:{node.port}"
            try:
                async with httpx.AsyncClient(
                    proxies={"http://": proxy_url, "https://": proxy_url},
                    timeout=8.0,
                    verify=False,
                ) as client:
                    start = time.monotonic()
                    resp = await client.get("http://httpbin.org/ip")
                    latency = (time.monotonic() - start) * 1000
                    if resp.status_code == 200:
                        try:
                            ip = resp.json().get("origin", "?")
                        except Exception:
                            ip = resp.text.strip()[:40]
                        alive.append({
                            "proxy": proxy_url,
                            "host": node.host,
                            "port": node.port,
                            "egress_ip": ip,
                            "latency_ms": round(latency, 1),
                        })
            except Exception:
                pass

    sample = nodes[:300]
    batch_size = 100
    for i in range(0, len(sample), batch_size):
        batch = sample[i:i+batch_size]
        await asyncio.gather(*[test_one(n) for n in batch])
        print(f"  Progress: {min(i+batch_size, len(sample))}/{len(sample)} | Alive: {len(alive)}")

    # Sort by latency
    alive.sort(key=lambda x: x["latency_ms"])

    # Save golden
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(GOLDEN_FILE, "w", encoding="utf-8") as f:
        for a in alive:
            f.write(f"{a['proxy']} | egress={a['egress_ip']} | {a['latency_ms']}ms\n")

    with open(NODES_FILE, "w", encoding="utf-8") as f:
        for a in alive:
            f.write(a["proxy"] + "\n")

    print()
    print(f"  ALIVE: {len(alive)} / {len(sample)} tested")
    if alive:
        print(f"  Top 5 fastest:")
        for a in alive[:5]:
            print(f"    {a['proxy']} -> {a['egress_ip']} ({a['latency_ms']}ms)")

    return alive


async def main():
    print("=" * 60)
    print("ProxyPool Pro — V2Ray + Easy Proxies Integration")
    print("=" * 60)
    start = time.monotonic()

    # Step 1: Download mihomo
    has_mihomo = await step1_download_mihomo()

    # Step 2: Fetch V2Ray subscriptions
    v2ray_nodes = await step2_fetch_subscriptions()

    # Step 3: Fetch easy_proxies Clash configs
    easy_nodes = await step3_fetch_easy_proxies()

    # Merge all nodes
    all_nodes = v2ray_nodes + easy_nodes
    print(f"\nTotal nodes collected: {len(all_nodes)}")

    # Step 4: Generate mihomo config (for later use)
    if all_nodes and has_mihomo:
        step4_generate_mihomo_config(all_nodes)

    # Step 5: Direct verification
    if all_nodes:
        alive = await step5_verify_nodes_directly(all_nodes)
    else:
        alive = []

    elapsed = time.monotonic() - start
    print()
    print("=" * 60)
    print(f"DONE in {elapsed:.1f}s")
    print(f"  Nodes collected:  {len(all_nodes)}")
    print(f"  Nodes alive:      {len(alive)}")
    if alive:
        print(f"  Saved to: {GOLDEN_FILE}")
        print(f"  Node list: {NODES_FILE}")
    if has_mihomo:
        print(f"\n  [TIP] To start mihomo as local HTTP proxy:")
        print(f"  {MIHOMO_BIN} -d {MIHOMO_DIR}")
        print(f"  Then use http://127.0.0.1:{LOCAL_HTTP_PORT} as your proxy")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
