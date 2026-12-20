import asyncio


class Connections:
    def __init__(self):
        self.clients = set()
        self.closing = False

    def add(self, transport):
        if self.closing:
            transport.abort()
        else:
            self.clients.add(transport)

    def discard(self, transport):
        self.clients.discard(transport)

    async def close(self, servers):
        self.closing = True
        for server in servers:
            server.close()
        for client in tuple(self.clients):
            client.close()
        waits = [asyncio.create_task(s.wait_closed()) for s in servers if hasattr(s, "wait_closed")]
        if waits:
            _, pending = await asyncio.wait(waits, timeout=1)
            if pending:
                for client in tuple(self.clients):
                    client.abort()
            await asyncio.gather(*waits)
        servers.clear()
