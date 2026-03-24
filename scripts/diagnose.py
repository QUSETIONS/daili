"""Diagnostic — test a small sample with multiple verify targets to find working combos."""

import asyncio
import random
import time

import httpx

PROXY_FILE = "data/scraped_proxies.txt"

# Multiple verify targets (in case some are blocked)
VERIFY_TARGETS = [
    ("httpbin", "http://httpbin.org/ip"),
    ("ipify", "https://api.ipify.org?format=json"),
    ("ip-api", "http://ip-api.com/json"),
    ("ifconfig", "https://ifconfig.me/ip"),
    ("baidu", "http://www.baidu.com"),
    ("httpbin_http", "http://httpbin.org/get"),
]

TIMEOUT = 10.0


async def test_direct():
    """Test direct connectivity (no proxy) to each target."""
    print("=" * 60)
    print("[Direct] Testing connectivity WITHOUT proxy...")
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        for name, url in VERIFY_TARGETS:
            try:
                start = time.monotonic()
                resp = await client.get(url)
                ms = (time.monotonic() - start) * 1000
                print(f"  {name}: {resp.status_code} ({ms:.0f}ms) [{len(resp.text)} bytes]")
            except Exception as e:
                print(f"  {name}: FAILED ({e.__class__.__name__})")


async def test_proxy_sample():
    """Test a random sample of proxies."""
    with open(PROXY_FILE) as f:
        all_proxies = [line.strip() for line in f if line.strip()]

    http_proxies = [p for p in all_proxies if p.startswith("http://")]

    # Pick 30 random proxies
    sample = random.sample(http_proxies, min(30, len(http_proxies)))
    print()
    print("=" * 60)
    print(f"[Proxy] Testing {len(sample)} random HTTP proxies...")
    print(f"  Target: http://httpbin.org/ip (HTTP) and http://www.baidu.com")

    alive_count = 0
    sem = asyncio.Semaphore(30)

    async def try_proxy(proxy_url):
        nonlocal alive_count
        async with sem:
            for name, url in [("baidu", "http://www.baidu.com"), ("httpbin", "http://httpbin.org/ip")]:
                try:
                    async with httpx.AsyncClient(
                        proxies={"http://": proxy_url, "https://": proxy_url},
                        timeout=TIMEOUT,
                        verify=False,
                    ) as client:
                        start = time.monotonic()
                        resp = await client.get(url)
                        ms = (time.monotonic() - start) * 1000
                        if resp.status_code == 200:
                            alive_count += 1
                            body = resp.text[:100]
                            print(f"  ALIVE {proxy_url} -> {name} ({ms:.0f}ms) [{body[:60]}]")
                            return True
                except Exception:
                    pass
            return False

    tasks = [try_proxy(p) for p in sample]
    results = await asyncio.gather(*tasks)
    print(f"\n  Result: {alive_count} alive / {len(sample)} tested")

    # Also test SOCKS if available
    socks_proxies = [p for p in all_proxies if p.startswith("socks5://")]
    if socks_proxies:
        print()
        print(f"[SOCKS5] {len(socks_proxies)} SOCKS5 proxies found. Testing 10...")
        socks_sample = random.sample(socks_proxies, min(10, len(socks_proxies)))
        socks_alive = 0
        for sp in socks_sample:
            try:
                async with httpx.AsyncClient(
                    proxies={"http://": sp, "https://": sp},
                    timeout=TIMEOUT,
                    verify=False,
                ) as client:
                    resp = await client.get("http://httpbin.org/ip")
                    if resp.status_code == 200:
                        socks_alive += 1
                        print(f"  ALIVE {sp} -> {resp.text[:60]}")
            except Exception as e:
                pass
        print(f"  SOCKS5 result: {socks_alive}/10")


async def main():
    await test_direct()
    await test_proxy_sample()
    print()
    print("=" * 60)
    print("Diagnostic complete.")


if __name__ == "__main__":
    asyncio.run(main())
