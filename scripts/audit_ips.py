"""
Switch mihomo to load-balance + round-robin, collect diverse egress IPs,
and do comprehensive quality audit.
"""

import asyncio
import json
import os
import time
from collections import Counter
from pathlib import Path

import httpx

DATA_DIR = Path(__file__).parent.parent / "data"
MIHOMO_DIR = DATA_DIR / "mihomo"
API_URL = "http://127.0.0.1:9090"
PROXY_URL = "http://127.0.0.1:7890"

IP_API_BATCH = "http://ip-api.com/batch"
IP_API_FIELDS = "status,message,country,countryCode,region,city,isp,org,as,proxy,hosting,query"


async def switch_to_load_balance():
    """Use mihomo API to switch GLOBAL group to load-balance."""
    print("[0] Switching proxy group to load-balance...")

    # First check current group config
    async with httpx.AsyncClient(timeout=5) as client:
        # Get available proxy groups
        resp = await client.get(f"{API_URL}/proxies")
        data = resp.json()
        proxies = data.get("proxies", {})

        # Check GLOBAL group
        global_group = proxies.get("GLOBAL", {})
        current = global_group.get("now", "?")
        all_options = global_group.get("all", [])
        print(f"  Current proxy: {current.encode('ascii','replace').decode('ascii')}")
        print(f"  Available options: {len(all_options)}")

        # We can't change the group type via API, so instead we'll
        # manually cycle through different proxies on each request
        # by switching the selected proxy before each test

        return all_options


async def collect_diverse_ips(all_proxies, target_count=50):
    """Cycle through different proxy nodes to get diverse egress IPs."""
    print(f"\n[1] Collecting diverse egress IPs (target: {target_count})...")

    egress_map = {}  # ip -> proxy_name
    failed = 0
    tested = 0

    async with httpx.AsyncClient(timeout=5) as api_client:
        for proxy_name in all_proxies:
            if len(egress_map) >= target_count:
                break

            # Skip non-proxy entries
            safe_name = proxy_name.encode("ascii", "replace").decode("ascii")
            if proxy_name in ("DIRECT", "REJECT", "auto-best", "load-balance", "PROXY"):
                continue

            # Switch mihomo to use this specific proxy
            try:
                await api_client.put(
                    f"{API_URL}/proxies/GLOBAL",
                    json={"name": proxy_name},
                    timeout=3,
                )
            except Exception:
                continue

            # Small delay for route change
            await asyncio.sleep(0.3)

            # Test egress through this proxy
            try:
                async with httpx.AsyncClient(
                    proxy=PROXY_URL,
                    timeout=12.0,
                    verify=False,
                ) as proxy_client:
                    resp = await proxy_client.get("http://httpbin.org/ip")
                    if resp.status_code == 200:
                        ip = resp.json().get("origin", "")
                        if ip and ip not in egress_map:
                            egress_map[ip] = safe_name
                            tested += 1
                    else:
                        failed += 1
            except Exception:
                failed += 1

            if (tested + failed) % 20 == 0:
                print(f"  Tested: {tested + failed} | Unique IPs: {len(egress_map)} | Failed: {failed}")

    print(f"  Collected {len(egress_map)} unique egress IPs (tested {tested + failed} nodes)")
    return egress_map


async def batch_quality_check(ips):
    """Check quality of IPs using ip-api.com batch endpoint."""
    print(f"\n[2] Quality checking {len(ips)} IPs via ip-api.com batch...")

    results = []
    ip_list = list(ips)

    async with httpx.AsyncClient(timeout=15) as client:
        for i in range(0, len(ip_list), 100):
            batch = ip_list[i:i+100]
            payload = [{"query": ip, "fields": IP_API_FIELDS} for ip in batch]
            try:
                resp = await client.post(IP_API_BATCH, json=payload)
                if resp.status_code == 200:
                    results.extend(resp.json())
                    print(f"  Batch {i//100 + 1}: {len(resp.json())} responses")
                elif resp.status_code == 429:
                    print(f"  Rate limited, waiting 60s...")
                    await asyncio.sleep(60)
                    resp = await client.post(IP_API_BATCH, json=payload)
                    if resp.status_code == 200:
                        results.extend(resp.json())
            except Exception as e:
                print(f"  Batch error: {e}")
            if i + 100 < len(ip_list):
                await asyncio.sleep(4)

    return results


def classify_and_save(quality_results, egress_map):
    """Classify IPs and save protected/blacklisted lists."""
    print(f"\n[3] Classifying and protecting...")

    clean = []
    dirty = []
    residential = []

    for r in quality_results:
        ip = r.get("query", "?")
        is_proxy = r.get("proxy", False)
        is_hosting = r.get("hosting", False)
        country = r.get("countryCode", "??")
        city = r.get("city", "?")
        isp = r.get("isp", "unknown")
        org = r.get("org", "unknown")
        asn = r.get("as", "unknown")
        proxy_name = egress_map.get(ip, "unknown")

        entry = {
            "ip": ip,
            "country": country,
            "city": city,
            "isp": isp,
            "org": org,
            "as": asn,
            "proxy_name": proxy_name,
            "proxy_detected": is_proxy,
            "hosting_detected": is_hosting,
        }

        if not is_proxy and not is_hosting:
            # Truly clean — residential IP!
            entry["grade"] = "A"
            entry["label"] = "RESIDENTIAL"
            residential.append(entry)
            clean.append(entry)
        elif not is_proxy and is_hosting:
            # Datacenter but not flagged as proxy — usable
            entry["grade"] = "B"
            entry["label"] = "DATACENTER_CLEAN"
            clean.append(entry)
        elif is_proxy and not is_hosting:
            # Flagged as proxy but not datacenter
            entry["grade"] = "C"
            entry["label"] = "PROXY_FLAGGED"
            dirty.append(entry)
        else:
            # Both proxy + hosting — worst quality
            entry["grade"] = "D"
            entry["label"] = "PROXY+DATACENTER"
            dirty.append(entry)

    # Save
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with open(DATA_DIR / "golden_protected.json", "w") as f:
        json.dump({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "description": "Protected clean IPs — Grade A (residential) and Grade B (datacenter clean)",
            "total": len(clean),
            "residential_count": len(residential),
            "ips": clean,
        }, f, indent=2, ensure_ascii=True)

    with open(DATA_DIR / "dirty_blacklisted.json", "w") as f:
        json.dump({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "description": "Blacklisted dirty IPs — Grade C (proxy flagged) and Grade D (proxy+datacenter)",
            "total": len(dirty),
            "ips": dirty,
        }, f, indent=2, ensure_ascii=True)

    with open(DATA_DIR / "ip_audit_report.txt", "w") as f:
        f.write(f"IP Quality Audit Report — {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("=" * 60 + "\n\n")
        f.write(f"Total IPs checked: {len(quality_results)}\n")
        f.write(f"Grade A (Residential):       {len([e for e in clean if e['grade']=='A'])}\n")
        f.write(f"Grade B (Datacenter Clean):  {len([e for e in clean if e['grade']=='B'])}\n")
        f.write(f"Grade C (Proxy Flagged):     {len([e for e in dirty if e['grade']=='C'])}\n")
        f.write(f"Grade D (Proxy+Datacenter):  {len([e for e in dirty if e['grade']=='D'])}\n")
        f.write("\n--- CLEAN (Protected) ---\n")
        for e in clean:
            f.write(f"  [{e['grade']}] {e['ip']} | {e['country']}/{e['city']} | {e['isp']} | via {e['proxy_name']}\n")
        f.write("\n--- DIRTY (Blacklisted) ---\n")
        for e in dirty:
            f.write(f"  [{e['grade']}] {e['ip']} | {e['country']}/{e['city']} | {e['label']} | {e['isp']} | via {e['proxy_name']}\n")

    return clean, dirty, residential


async def main():
    print("=" * 60)
    print("ProxyPool Pro — Comprehensive IP Quality Audit")
    print("=" * 60)
    start = time.monotonic()

    # Get available proxies
    all_proxies = await switch_to_load_balance()

    # Collect diverse egress IPs by cycling nodes
    egress_map = await collect_diverse_ips(all_proxies, target_count=5000)

    if not egress_map:
        print("\nNo egress IPs collected! Check mihomo status.")
        return

    # Quality check
    quality_results = await batch_quality_check(list(egress_map.keys()))

    # Classify and save
    clean, dirty, residential = classify_and_save(quality_results, egress_map)

    elapsed = time.monotonic() - start

    # Summary
    print()
    print("=" * 60)
    print(f"IP Quality Audit Complete ({elapsed:.1f}s)")
    print("=" * 60)
    total = len(clean) + len(dirty)
    print(f"  Total unique egress IPs: {total}")
    print()
    a_count = len([e for e in clean if e['grade'] == 'A'])
    b_count = len([e for e in clean if e['grade'] == 'B'])
    c_count = len([e for e in dirty if e['grade'] == 'C'])
    d_count = len([e for e in dirty if e['grade'] == 'D'])
    print(f"  Grade A (Residential):       {a_count}  PROTECTED")
    print(f"  Grade B (Datacenter Clean):  {b_count}  PROTECTED")
    print(f"  Grade C (Proxy Flagged):     {c_count}  BLACKLISTED")
    print(f"  Grade D (Proxy+Datacenter):  {d_count}  BLACKLISTED")

    # Country distribution
    if clean:
        countries = Counter(e["country"] for e in clean)
        print()
        print("  Clean IP countries:")
        for c, cnt in countries.most_common(10):
            print(f"    {c}: {cnt}")

    if clean:
        print()
        print("  Best clean IPs:")
        for e in clean[:10]:
            print(f"    [{e['grade']}] {e['ip']} | {e['country']}/{e['city']} | {e['isp']}")

    print()
    print("  Files saved:")
    print("    data/golden_protected.json")
    print("    data/dirty_blacklisted.json")
    print("    data/ip_audit_report.txt")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
