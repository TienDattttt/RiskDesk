"""Single fixed SQL upstream; no credentials, arbitrary targets or HTTP endpoints."""
import asyncio
import os


async def forward(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    finally:
        writer.close()


async def accept(reader, writer):
    try:
        upstream_reader, upstream_writer = await asyncio.open_connection(os.environ['SQL_UPSTREAM'], 1433)
        await asyncio.gather(forward(reader, upstream_writer), forward(upstream_reader, writer))
    except (OSError, ConnectionError):
        writer.close()


async def main():
    server = await asyncio.start_server(accept, '0.0.0.0', 1433)
    async with server:
        await server.serve_forever()


asyncio.run(main())
