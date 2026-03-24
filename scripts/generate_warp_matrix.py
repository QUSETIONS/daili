#!/usr/bin/env python3
import os
import yaml

WARP_COUNT = 10
START_PORT = 10801

def main():
    print(f"🚧 Generating Cloudflare WARP Matrix with {WARP_COUNT} nodes...")
    
    compose_dict = {
        "version": "3.8",
        "services": {}
    }
    
    proxies_to_add = []
    
    for i in range(1, WARP_COUNT + 1):
        port = START_PORT + i - 1
        service_name = f"warp-{i:02d}"
        
        compose_dict["services"][service_name] = {
            "image": "monius/docker-warp-socks:latest",
            "container_name": service_name,
            "restart": "unless-stopped",
            "cap_add": ["NET_ADMIN"],
            "sysctls": {
                "net.ipv6.conf.all.disable_ipv6": 0,
                "net.ipv4.conf.all.src_valid_mark": 1
            },
            "ports": [
                f"{port}:1080"
            ]
        }
        
        # In a real deployed environment, the proxy pool would refer to the docker internal hostname
        # or the host IP. Assuming proxy pool runs on the host or we just use 127.0.0.1 for local testing.
        # It's better to use host.docker.internal if proxy-pool is in docker, but 
        # for simplicity we'll write the docker bridge IP or 127.0.0.1.
        proxies_to_add.append(f"socks5://host.docker.internal:{port}")

    out_dir = os.path.join(os.path.dirname(__file__), "..", "warp-matrix")
    os.makedirs(out_dir, exist_ok=True)
    out_file = os.path.join(out_dir, "docker-compose.yml")
    
    with open(out_file, "w", encoding="utf-8") as f:
        yaml.dump(compose_dict, f, default_flow_style=False, sort_keys=False)
        
    print(f"✅ Generated {out_file}")
    
    # Append to proxies.txt
    data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    os.makedirs(data_dir, exist_ok=True)
    data_file = os.path.join(data_dir, "proxies.txt")
    
    existing_proxies = set()
    if os.path.exists(data_file):
        with open(data_file, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                existing_proxies.add(line.strip())
                
    with open(data_file, "a", encoding="utf-8") as f:
        added = 0
        for p in proxies_to_add:
            if p not in existing_proxies:
                f.write(p + "\n")
                added += 1
                
    print(f"✅ Appended {added} WARP SOCKS5 endpoints to data/proxies.txt")
    
    print("\n👉 To start the WARP matrix:")
    print("   cd warp-matrix")
    print("   docker compose up -d")

if __name__ == "__main__":
    main()
