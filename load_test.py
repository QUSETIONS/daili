import asyncio
import httpx
from collections import Counter
import time

async def fetch(client, platform_id, i):
    try:
        r = await client.get("http://localhost:8000/acquire", params={"platform_id": platform_id})
        if r.status_code == 200:
            data = r.json()
            return data.get("endpoint", "unknown"), data.get("egress_ip", "unknown")
        else:
            return "error", str(r.status_code)
    except Exception as e:
        return "error", str(e)

async def main():
    print("Starting load test on /acquire endpoint...")
    start_time = time.time()
    
    async with httpx.AsyncClient() as client:
        r_plat = await client.get("http://localhost:8000/api/v1/platforms")
        platforms = r_plat.json().get("items", [])
        if not platforms:
            print("No platforms found!")
            return
        platform_id = platforms[0]["id"]
        print(f"Using platform {platform_id}")
        
        tasks = [fetch(client, platform_id, i) for i in range(200)]
        results = await asyncio.gather(*tasks)
    
    end_time = time.time()
    print(f"Completed 200 requests in {end_time - start_time:.2f} seconds.")
    
    endpoints = Counter([r[0] for r in results])
    egress_ips = Counter([r[1] for r in results])
    
    print("\nEndpoints distribution:")
    for ep, count in endpoints.most_common(10):
        print(f"  {ep}: {count}")
        
    print("\nEgress IP distribution:")
    for ip, count in egress_ips.most_common(10):
        print(f"  {ip}: {count}")

if __name__ == "__main__":
    asyncio.run(main())
