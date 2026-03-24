"""Regenerate simplified mihomo config and restart the kernel."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml

DATA_DIR = Path(__file__).parent.parent / "data"
MIHOMO_DIR = DATA_DIR / "mihomo"
MIHOMO_BIN = MIHOMO_DIR / ("mihomo.exe" if sys.platform == "win32" else "mihomo")
MIHOMO_CONFIG = MIHOMO_DIR / "config.yaml"


def kill_existing():
    """Kill any running mihomo."""
    if sys.platform == "win32":
        os.system("taskkill /f /im mihomo.exe 2>nul")
    else:
        os.system("pkill -f mihomo 2>/dev/null")
    time.sleep(2)
    print("Killed existing mihomo processes")


def generate_simple_config():
    """Minimal, no-frills config that just works."""
    config = {
        "mixed-port": 7890,
        "socks-port": 7891,
        "external-controller": "127.0.0.1:9090",
        "allow-lan": True,
        "mode": "global",  # Global mode = ALL traffic through proxy
        "log-level": "warning",
        "ipv6": False,

        # Simple DNS — no fake-ip, just redir-host
        "dns": {
            "enable": True,
            "listen": "0.0.0.0:1053",
            "enhanced-mode": "redir-host",
            "nameserver": [
                "223.5.5.5",
                "119.29.29.29",
                "8.8.8.8",
            ],
        },

        # Proxy providers — remote subscription URLs
        "proxy-providers": {
            "v2ray-aggregator": {
                "type": "http",
                "url": "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge_yaml.yml",
                "interval": 1800,
                "path": "./providers/v2ray-agg.yaml",
                "health-check": {
                    "enable": True,
                    "url": "http://cp.cloudflare.com/generate_204",
                    "interval": 120,
                },
            },
            "ermaozi": {
                "type": "http",
                "url": "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/clash.yml",
                "interval": 1800,
                "path": "./providers/ermaozi.yaml",
                "health-check": {
                    "enable": True,
                    "url": "http://cp.cloudflare.com/generate_204",
                    "interval": 120,
                },
            },
        },

        "proxy-groups": [
            {
                "name": "GLOBAL",
                "type": "url-test",
                "use": ["v2ray-aggregator", "ermaozi"],
                "url": "http://cp.cloudflare.com/generate_204",
                "interval": 120,
                "tolerance": 100,
            },
        ],

        "rules": [
            "MATCH,GLOBAL",
        ],
    }

    os.makedirs(MIHOMO_DIR / "providers", exist_ok=True)
    with open(MIHOMO_CONFIG, "w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    print(f"Config: {MIHOMO_CONFIG}")
    print("  Mode: global (ALL traffic through proxy)")
    print("  DNS: redir-host (no fake-ip)")
    print("  Providers: v2ray-aggregator, ermaozi")
    print("  Strategy: url-test (auto best)")


def start_and_test():
    """Start mihomo and test after warmup."""
    print(f"\nStarting mihomo ({MIHOMO_BIN})...")
    proc = subprocess.Popen(
        [str(MIHOMO_BIN), "-d", str(MIHOMO_DIR)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    print(f"  PID: {proc.pid}")

    # Wait for subscription fetch + health check
    print("  Waiting 15s for subscription download + health checks...")
    time.sleep(15)

    if proc.poll() is not None:
        print(f"  ERROR: mihomo exited ({proc.returncode})")
        output = proc.stdout.read().decode("utf-8", errors="replace")
        print(output[-500:])
        return

    # Check alive count
    import httpx
    try:
        resp = httpx.get("http://127.0.0.1:9090/providers/proxies", timeout=5)
        data = resp.json()
        alive = 0
        total = 0
        for name, prov in data.get("providers", {}).items():
            if name in ("DIRECT", "REJECT", "COMPATIBLE"):
                continue
            for p in prov.get("proxies", []):
                ptype = p.get("type", "")
                if ptype in ("Selector", "URLTest", "LoadBalance", "Direct", "Reject", "Compatible"):
                    continue
                total += 1
                if p.get("alive", False):
                    alive += 1
        print(f"\n  Nodes: {alive}/{total} alive")
    except Exception as e:
        print(f"  API check failed: {e}")

    # Test proxy
    print("\n  Testing proxy...")
    import httpx
    tests = [
        ("httpbin", "http://httpbin.org/ip", 25),
        ("ip-api", "http://ip-api.com/json", 20),
        ("baidu", "http://www.baidu.com", 20),
    ]

    for name, url, timeout_s in tests:
        try:
            c = httpx.Client(proxy="http://127.0.0.1:7890", timeout=float(timeout_s), verify=False)
            start = time.monotonic()
            r = c.get(url)
            ms = (time.monotonic() - start) * 1000
            print(f"  {name}: HTTP {r.status_code} ({ms:.0f}ms) [{r.text[:80].strip()}]")
            c.close()
        except Exception as e:
            print(f"  {name}: FAILED ({type(e).__name__})")

    print(f"\n  mihomo running (PID {proc.pid})")
    print(f"  HTTP: http://127.0.0.1:7890")
    print(f"  SOCKS5: socks5://127.0.0.1:7891")


def main():
    print("=" * 60)
    print("mihomo Quick Restart")
    print("=" * 60)

    kill_existing()
    generate_simple_config()
    start_and_test()


if __name__ == "__main__":
    main()
