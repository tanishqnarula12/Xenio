import asyncio


async def fetch(item_id, delay=0.05):
    await asyncio.sleep(delay * (item_id % 3))
    return {"id": item_id, "name": f"item-{item_id}"}


async def fetch_all(ids):
    tasks = [fetch(i) for i in ids]
    return list(await asyncio.gather(*tasks))
