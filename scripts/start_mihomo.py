"""
Build a proper mihomo config that uses mihomo's native proxy-provider 
to fetch and manage V2Ray subscriptions directly.

This is much cleaner than parsing ourselves — mihomo handles vmess/vless/trojan natively.
"""

import os
import sys
import subprocess
import time
from pathlib import Path

import yaml

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
MIHOMO_DIR = DATA_DIR / "mihomo"
MIHOMO_BIN = MIHOMO_DIR / ("mihomo.exe" if sys.platform == "win32" else "mihomo")
MIHOMO_CONFIG = MIHOMO_DIR / "config.yaml"

LOCAL_HTTP_PORT = 7890
LOCAL_SOCKS_PORT = 7891
LOCAL_API_PORT = 9090

# Subscription URLs that return Clash/mihomo-compatible YAML
PROVIDERS = {
    "v2ray-aggregator": {
        "type": "http",
        "url": "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge_yaml.yml",
        "interval": 1800,
        "health-check": {
            "enable": True,
            "url": "http://cp.cloudflare.com/generate_204",
            "interval": 300,
        },
    },
    "mfuu-clash": {
        "type": "http",
        "url": "https://raw.githubusercontent.com/mfuu/v2ray/master/clash.yaml",
        "interval": 1800,
        "health-check": {
            "enable": True,
            "url": "http://cp.cloudflare.com/generate_204",
            "interval": 300,
        },
    },
    "ermaozi-clash": {
        "type": "http",
        "url": "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/clash.yml",
        "interval": 1800,
        "health-check": {
            "enable": True,
            "url": "http://cp.cloudflare.com/generate_204",
            "interval": 300,
        },
    },
    "freefq-clash": {
        "type": "http",
        "url": "https://raw.githubusercontent.com/freefq/free/master/v2",
        "interval": 1800,
        "health-check": {
            "enable": True,
            "url": "http://cp.cloudflare.com/generate_204",
            "interval": 300,
        },
    },
}


def generate_config():
    """Generate mihomo config with proxy-providers for native subscription support."""
    config = {
        "mixed-port": LOCAL_HTTP_PORT,
        "socks-port": LOCAL_SOCKS_PORT,
        "external-controller": f"127.0.0.1:{LOCAL_API_PORT}",
        "allow-lan": True,
        "bind-address": "*",
        "mode": "rule",
        "log-level": "info",
        "ipv6": False,
        "unified-delay": True,
        "tcp-concurrent": True,
        "find-process-mode": "off",

        "dns": {
            "enable": True,
            "listen": "0.0.0.0:1053",
            "ipv6": False,
            "enhanced-mode": "fake-ip",
            "fake-ip-range": "198.18.0.1/16",
            "nameserver": [
                "223.5.5.5",
                "119.29.29.29",
            ],
            "fallback": [
                "8.8.8.8",
                "1.1.1.1",
                "tls://dns.google",
            ],
            "fallback-filter": {
                "geoip": True,
                "geoip-code": "CN",
            },
        },

        "proxy-providers": PROVIDERS,

        "proxy-groups": [
            {
                "name": "PROXY",
                "type": "select",
                "proxies": ["auto-best", "load-balance", "DIRECT"],
            },
            {
                "name": "auto-best",
                "type": "url-test",
                "use": list(PROVIDERS.keys()),
                "url": "http://cp.cloudflare.com/generate_204",
                "interval": 300,
                "tolerance": 50,
            },
            {
                "name": "load-balance",
                "type": "load-balance",
                "use": list(PROVIDERS.keys()),
                "url": "http://cp.cloudflare.com/generate_204",
                "interval": 300,
                "strategy": "round-robin",
            },
        ],

        "rules": [
            # Direct for CN traffic
            "GEOIP,CN,DIRECT",
            # Everything else through proxy
            "MATCH,PROXY",
        ],
    }

    MIHOMO_DIR.mkdir(parents=True, exist_ok=True)
    with open(MIHOMO_CONFIG, "w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    print(f"Config written to: {MIHOMO_CONFIG}")
    print(f"  Proxy providers: {len(PROVIDERS)}")
    print(f"  Local HTTP port: {LOCAL_HTTP_PORT}")
    print(f"  Local SOCKS port: {LOCAL_SOCKS_PORT}")
    print(f"  API controller: 127.0.0.1:{LOCAL_API_PORT}")
    return config


def start_mihomo():
    """Start mihomo process."""
    if not MIHOMO_BIN.exists():
        print(f"ERROR: mihomo not found at {MIHOMO_BIN}")
        print("Run v2ray_integration.py first to download it")
        return None

    print(f"\nStarting mihomo: {MIHOMO_BIN}")
    print(f"  Config dir: {MIHOMO_DIR}")

    proc = subprocess.Popen(
        [str(MIHOMO_BIN), "-d", str(MIHOMO_DIR)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=str(MIHOMO_DIR),
    )

    print(f"  PID: {proc.pid}")
    print("  Waiting 8s for startup + subscription fetch...")
    time.sleep(8)

    if proc.poll() is not None:
        output = proc.stdout.read()
        print(f"  ERROR: mihomo exited with code {proc.returncode}")
        print(output[-500:])
        return None

    print("  mihomo is running!")
    return proc


def verify_through_mihomo():
    """Verify the local proxy works."""
    import httpx

    proxy_url = f"http://127.0.0.1:{LOCAL_HTTP_PORT}"
    print(f"\nVerifying through mihomo proxy ({proxy_url})...")

    try:
        client = httpx.Client(
            proxies={"http://": proxy_url, "https://": proxy_url},
            timeout=15.0,
            verify=False,
        )

        # Test 1: ipify
        print("  Test 1: ipify...", end=" ")
        resp = client.get("https://api.ipify.org?format=json")
        if resp.status_code == 200:
            ip = resp.json().get("ip", "?")
            print(f"OK (egress IP: {ip})")
        else:
            print(f"FAILED (HTTP {resp.status_code})")

        # Test 2: httpbin
        print("  Test 2: httpbin...", end=" ")
        resp = client.get("http://httpbin.org/ip")
        if resp.status_code == 200:
            ip = resp.json().get("origin", "?")
            print(f"OK (origin: {ip})")
        else:
            print(f"FAILED (HTTP {resp.status_code})")

        # Test 3: Google (test GFW bypass)
        print("  Test 3: google...", end=" ")
        resp = client.get("https://www.google.com", timeout=10.0)
        print(f"OK (HTTP {resp.status_code}, {len(resp.text)} bytes)")

        client.close()
        return True

    except Exception as e:
        print(f"  FAILED: {e}")
        return False


def query_mihomo_api():
    """Query mihomo API for proxy status."""
    import httpx

    api_url = f"http://127.0.0.1:{LOCAL_API_PORT}"
    try:
        client = httpx.Client(timeout=5.0)

        # Get providers
        resp = client.get(f"{api_url}/providers/proxies")
        if resp.status_code == 200:
            data = resp.json()
            providers = data.get("providers", {})
            for name, prov in providers.items():
                if name in ("DIRECT", "REJECT", "COMPATIBLE"):
                    continue
                proxies = prov.get("proxies", [])
                alive_count = sum(1 for p in proxies if p.get("alive", False))
                total = len(proxies)
                print(f"  Provider [{name}]: {alive_count}/{total} alive")

                # Show top 5 alive by delay
                alive_proxies = [p for p in proxies if p.get("alive", False)]
                alive_proxies.sort(key=lambda p: p.get("history", [{}])[-1].get("delay", 9999) if p.get("history") else 9999)
                for p in alive_proxies[:5]:
                    delay = p.get("history", [{}])[-1].get("delay", "?") if p.get("history") else "?"
                    print(f"    {p['name']}: {delay}ms")

        client.close()
    except Exception as e:
        print(f"  API query failed: {e}")


def main():
    print("=" * 60)
    print("ProxyPool Pro — mihomo Kernel Launcher")
    print("=" * 60)

    # Step 1: Generate config
    generate_config()

    # Step 2: Start mihomo
    proc = start_mihomo()
    if proc is None:
        return

    try:
        # Step 3: Query API for proxy status
        print("\nQuerying mihomo API for proxy status...")
        query_mihomo_api()

        # Step 4: Verify proxy works
        success = verify_through_mihomo()

        if success:
            print("\n" + "=" * 60)
            print("SUCCESS! mihomo proxy is working!")
            print(f"  HTTP proxy:  http://127.0.0.1:{LOCAL_HTTP_PORT}")
            print(f"  SOCKS proxy: socks5://127.0.0.1:{LOCAL_SOCKS_PORT}")
            print(f"  API:         http://127.0.0.1:{LOCAL_API_PORT}")
            print()
            print("  mihomo is running in the background (PID: {}).".format(proc.pid))
            print("  Press Ctrl+C to stop.")
            print("=" * 60)

            # Keep running
            while True:
                time.sleep(60)
                if proc.poll() is not None:
                    print("mihomo exited!")
                    break
        else:
            print("\nProxy not working yet. mihomo may need more time to test nodes.")
            print("Let it run and try again in 30s...")
            print(f"  PID: {proc.pid}")

            # Wait and retry
            time.sleep(25)
            print("\nRetrying verification...")
            query_mihomo_api()
            verify_through_mihomo()

            print(f"\nmihomo is running (PID: {proc.pid})")
            print("Press Ctrl+C to stop.")
            while True:
                time.sleep(60)
                if proc.poll() is not None:
                    break

    except KeyboardInterrupt:
        print("\nStopping mihomo...")
        proc.terminate()
        proc.wait(timeout=5)
        print("Stopped.")


if __name__ == "__main__":
    main()
