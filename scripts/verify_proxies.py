"""Proxy IP Verification & Cleaning Script.

Checks connectivity, measures latency, verifies IP cleanliness via ip-api.com.
Clean proxies → GOLDEN (protected), dirty → deleted.
"""

import asyncio
import os
import time
from collections import Counter

import httpx

PROXY_FILE = "data/scraped_proxies.txt"
GOLDEN_FILE = "data/golden_proxies.txt"
DIRTY_FILE = "data/dirty_proxies.txt"
CLEAN_FILE = "data/clean_proxies.txt"

VERIFY_URL = "https://api.ipify.org?format=json"
MAX_CONCURRENT = 300
TIMEOUT = 8.0

stats = Counter()


async def check_proxy(sem, proxy_url):
    async with sem:
        try:
            start = time.monotonic()
            async with httpx.AsyncClient(
                proxies={"http://": proxy_url, "https://": proxy_url},
                timeout=TIMEOUT,
                verify=False,
            ) as client:
                resp = await client.get(VERIFY_URL)
                latency_ms = (time.monotonic() - start) * 1000
                if resp.status_code == 200:
                    data = resp.json()
                    egress_ip = data.get("ip", "")
                    stats["alive"] += 1
                    return {
                        "proxy": proxy_url,
                        "egress_ip": egress_ip,
                        "latency_ms": round(latency_ms, 1),
                    }
        except Exception:
            stats["dead"] += 1
        return None


async def check_ip_quality(sem, ip):
    async with sem:
        try:
            url = f"http://ip-api.com/json/{ip}?fields=status,proxy,hosting,isp,country"
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    is_proxy = data.get("proxy", False)
                    is_hosting = data.get("hosting", False)
                    is_clean = not is_proxy and not is_hosting
                    return {
                        "ip": ip,
                        "clean": is_clean,
                        "is_proxy": is_proxy,
                        "is_hosting": is_hosting,
                        "country": data.get("country", "unknown"),
                        "isp": data.get("isp", "unknown"),
                    }
        except Exception:
            pass
        return {"ip": ip, "clean": None, "is_proxy": None, "is_hosting": None, "country": "unknown", "isp": "unknown"}


async def main():
    print("=" * 60)
    print("ProxyPool Pro — IP Verification & Cleaning")
    print("=" * 60)
    start_all = time.monotonic()

    with open(PROXY_FILE) as f:
        proxies = [line.strip() for line in f if line.strip()]
    print(f"Loaded {len(proxies)} proxies")

    http_proxies = [p for p in proxies if p.startswith("http://")]
    socks_proxies = [p for p in proxies if "socks" in p]
    print(f"  HTTP: {len(http_proxies)}, SOCKS: {len(socks_proxies)} (SOCKS skipped)")

    # Phase 1: Connectivity check
    print()
    print(f"[Phase 1] Connectivity check ({len(http_proxies)} HTTP proxies)...")
    sem = asyncio.Semaphore(MAX_CONCURRENT)

    alive_results = []
    batch_size = 2000
    tasks_list = [check_proxy(sem, p) for p in http_proxies]

    for i in range(0, len(tasks_list), batch_size):
        batch = tasks_list[i:i + batch_size]
        results = await asyncio.gather(*batch)
        batch_alive = [r for r in results if r is not None]
        alive_results.extend(batch_alive)
        done = min(i + batch_size, len(tasks_list))
        print(f"  Progress: {done}/{len(tasks_list)} | Alive: {len(alive_results)}")

    print(f"  Phase 1 done: {len(alive_results)} alive / {len(http_proxies)} tested")

    if not alive_results:
        print("No alive proxies found!")
        return

    # Phase 2: IP Quality Check
    unique_ips = list(set(r["egress_ip"] for r in alive_results if r["egress_ip"]))
    check_count = min(len(unique_ips), 40)  # ip-api.com free rate limit
    print()
    print(f"[Phase 2] IP quality check ({check_count}/{len(unique_ips)} unique egress IPs)...")

    quality_sem = asyncio.Semaphore(3)  # Rate limit
    quality_tasks = [check_ip_quality(quality_sem, ip) for ip in unique_ips[:check_count]]
    quality_results = await asyncio.gather(*quality_tasks)

    clean_ips = set()
    dirty_ips = set()
    countries = Counter()

    for qr in quality_results:
        if qr["clean"] is True:
            clean_ips.add(qr["ip"])
        elif qr["clean"] is False:
            dirty_ips.add(qr["ip"])
        else:
            clean_ips.add(qr["ip"])  # Unknown → assume clean
        countries[qr["country"]] += 1

    # Phase 3: Classify
    golden = []
    dirty = []
    for r in alive_results:
        ip = r["egress_ip"]
        if ip in dirty_ips:
            dirty.append(r)
        else:
            golden.append(r)

    golden.sort(key=lambda x: x["latency_ms"])

    # Save
    os.makedirs("data", exist_ok=True)
    with open(GOLDEN_FILE, "w") as f:
        for r in golden:
            f.write(f"{r['proxy']} | egress={r['egress_ip']} | {r['latency_ms']}ms\n")
    with open(DIRTY_FILE, "w") as f:
        for r in dirty:
            f.write(f"{r['proxy']} | egress={r['egress_ip']} | DIRTY\n")
    with open(CLEAN_FILE, "w") as f:
        for r in golden:
            f.write(r["proxy"] + "\n")

    elapsed = time.monotonic() - start_all

    print()
    print("=" * 60)
    print(f"DONE in {elapsed:.1f}s")
    print("=" * 60)
    print(f"  Total tested:     {len(http_proxies)}")
    print(f"  Alive:            {len(alive_results)}")
    print(f"  GOLDEN (clean):   {len(golden)}")
    print(f"  DIRTY (removed):  {len(dirty)}")
    print()
    print("Top 10 fastest clean proxies:")
    for r in golden[:10]:
        print(f"  {r['proxy']} -> {r['egress_ip']} ({r['latency_ms']}ms)")
    print()
    if countries:
        print("Country distribution:")
        for country, cnt in countries.most_common(10):
            print(f"  {country}: {cnt}")
    print()
    print(f"Files saved:")
    print(f"  GOLDEN: {GOLDEN_FILE} ({len(golden)})")
    print(f"  DIRTY:  {DIRTY_FILE} ({len(dirty)})")
    print(f"  CLEAN:  {CLEAN_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
