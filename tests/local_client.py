"""Run requests against the app in memory, without opening a port."""
import asyncio
import httpx


class LocalClient:
    def __init__(self, app):
        self.app = app

    async def request(self, method, path, **kwargs):
        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            return await client.request(method, path, **kwargs)

    def get(self, path):
        return asyncio.run(self.request("GET", path))

    def post(self, path, **kwargs):
        return asyncio.run(self.request("POST", path, **kwargs))
