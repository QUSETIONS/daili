"""Final verification and export of mihomo alive proxies."""

import json
import time
import httpx

API_URL = "http://127.0.0.1:9090"
PROXY_URL = "http://127.0.0.1:7890"


def main():
    print("=" * 60)
    print("mihomo Proxy - Final Check & Export")
    print("=" * 60)

    # 1. Query API for alive nodes
    print("\n[1] Querying providers...")
    resp = httpx.get(f"{API_URL}/providers/proxies", timeout=5)
    data = resp.json()

    alive_nodes = []
    for name, prov in data.get("providers", {}).items():
        if name in ("DIRECT", "REJECT", "COMPATIBLE"):
            continue
        for p in prov.get("proxies", []):
            if not p.get("alive", False):
                continue
            ptype = p.get("type", "?")
            if ptype in ("Selector", "URLTest", "LoadBalance", "Direct", "Reject", "Compatible"):
                continue
            delay = 9999
            if p.get("history"):
                delay = p["history"][-1].get("delay", 9999)
            safe_name = p.get("name", "?").encode("ascii", "replace").decode("ascii")
            alive_nodes.append({
                "name": safe_name,
                "type": ptype,
                "delay_ms": delay,
                "provider": name,
            })

    alive_nodes.sort(key=lambda x: x["delay_ms"])
    print(f"  Total alive proxy nodes: {len(alive_nodes)}")

    # 2. Test HTTP through proxy
    print("\n[2] Testing proxy (HTTP-only, longer timeout)...")
    tests = [
        ("baidu", "http://www.baidu.com"),
        ("httpbin", "http://httpbin.org/ip"),
        ("ip-api", "http://ip-api.com/json"),
    ]
    for name, url in tests:
        try:
            start = time.monotonic()
            c = httpx.Client(proxy=PROXY_URL, timeout=20.0, verify=False)
            r = c.get(url)
            ms = (time.monotonic() - start) * 1000
            body = r.text[:100].strip()
            print(f"  {name}: HTTP {r.status_code} ({ms:.0f}ms) [{body}]")
            c.close()
        except Exception as e:
            print(f"  {name}: FAILED ({type(e).__name__}: {e})")

    # 3. Export
    print("\n[3] Exporting...")
    with open("data/mihomo_alive_nodes.json", "w") as f:
        json.dump(alive_nodes, f, indent=2, ensure_ascii=True)

    with open("data/mihomo_alive_summary.txt", "w") as f:
        f.write(f"Total alive: {len(alive_nodes)}\n\n")
        for n in alive_nodes[:50]:
            f.write(f"{n['name']} | {n['type']} | {n['delay_ms']}ms | {n['provider']}\n")
        if len(alive_nodes) > 50:
            f.write(f"\n... and {len(alive_nodes)-50} more\n")

    print(f"  Saved {len(alive_nodes)} nodes to data/mihomo_alive_nodes.json")
    print(f"  Summary: data/mihomo_alive_summary.txt")

    # 4. Show top 10
    print(f"\n[4] Top 10 fastest nodes:")
    for n in alive_nodes[:10]:
        print(f"  {n['name'][:50]} | {n['type']} | {n['delay_ms']}ms")

    # 5. Summary
    from collections import Counter
    types = Counter(n["type"] for n in alive_nodes)
    print(f"\n[5] Protocol distribution:")
    for t, c in types.most_common():
        print(f"  {t}: {c}")

    print("\n" + "=" * 60)
    print(f"RESULT: {len(alive_nodes)} alive proxy nodes via mihomo")
    print(f"  HTTP proxy:  http://127.0.0.1:7890")
    print(f"  SOCKS proxy: socks5://127.0.0.1:7891")
    print("=" * 60)


if __name__ == "__main__":
    main()
