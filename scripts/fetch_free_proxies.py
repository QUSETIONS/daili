#!/usr/bin/env python3
import urllib.request
import urllib.error
import os

URLS = [
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks4.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/all.txt",
    "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/all/data.txt"
]

def main():
    print("🚀 Fetching 50,000+ free proxies from GitHub...")
    proxies = set()
    for url in URLS:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=15) as response:
                text = response.read().decode('utf-8')
                for line in text.splitlines():
                    p = line.strip()
                    if p:
                        if "://" not in p:
                            if "socks4.txt" in url:
                                p = f"socks4://{p}"
                            elif "socks5.txt" in url:
                                p = f"socks5://{p}"
                            else:
                                p = f"http://{p}"
                        proxies.add(p)
            print(f"✅ Fetched from {url.split('/')[-1]} ({len(proxies)} total so far)")
        except urllib.error.URLError as e:
            print(f"❌ Failed to fetch {url}: {e.reason}")
        except Exception as e:
            print(f"❌ Failed to fetch {url}: {e}")

    out_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    os.makedirs(out_dir, exist_ok=True)
    out_file = os.path.join(out_dir, "proxies.txt")

    # Read existing proxies to preserve them (like WARP proxies)
    existing_proxies = set()
    if os.path.exists(out_file):
        with open(out_file, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                p = line.strip()
                if p and not p.startswith("#"):
                    existing_proxies.add(p)
    
    merged_proxies = existing_proxies.union(proxies)

    with open(out_file, "w", encoding="utf-8") as f:
        f.write("# Auto-generated Proxy Seed File\n")
        # Write WARP proxies first if they exist
        warp_proxies = [p for p in merged_proxies if "127.0.0.1:" in p or "localhost:" in p]
        for p in warp_proxies:
            f.write(p + "\n")
        # Write the rest
        rest_proxies = [p for p in merged_proxies if p not in warp_proxies]
        for p in rest_proxies:
            f.write(p + "\n")

    print(f"\n🎉 Successfully saved {len(merged_proxies)} unique proxies to {out_file}!")
    print("👉 Now run 'docker compose up' in the repository root to let the 200-thread worker clean them!")

if __name__ == "__main__":
    main()
