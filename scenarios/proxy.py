"""TLS reverse proxy with reproducible latency, rate and lost-response faults."""

import asyncio
import json
from pathlib import Path
import ssl

PROFILE = Path("/tmp/profile.json")
profile_id = None
fired = set()


async def handle(reader, writer):
    global profile_id, fired
    upstream = None
    try:
        headers = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 60)
        lines = headers.decode("latin1").split("\r\n")
        method, path, _ = lines[0].split(" ")
        length = next(
            (int(x.split(":", 1)[1]) for x in lines[1:] if x.lower().startswith("content-length:")), 0
        )
        profile = json.loads(PROFILE.read_text()) if PROFILE.exists() else {"mode": "normal", "id": "initial"}
        if profile_id != profile["id"]:
            profile_id = profile["id"]
            fired = set()
        mode = profile["mode"]
        data = await reader.readexactly(length)
        if mode == "disconnect" and method == "PUT" and "upload" not in fired:
            fired.add("upload")
            writer.transport.abort()
            return
        if mode == "slow":
            await asyncio.sleep(0.125)
        remote, upstream = await asyncio.open_connection("owner", 8766)
        cleaned = [
            x for x in lines[1:] if x and not x.lower().startswith(("connection:", "accept-encoding:"))
        ]
        forward = (lines[0] + "\r\n" + "\r\n".join(cleaned) + "\r\nConnection: close\r\n\r\n").encode(
            "latin1"
        )
        upstream.write(forward)
        await upstream.drain()
        for offset in range(0, len(data), 16384):
            block = data[offset : offset + 16384]
            upstream.write(block)
            await upstream.drain()
            if mode == "slow":
                await asyncio.sleep(len(block) / 125000)
        response = await remote.readuntil(b"\r\n\r\n")
        if (
            mode == "disconnect"
            and method == "POST"
            and path.endswith("/submissions")
            and "submission" not in fired
        ):
            fired.add("submission")
            await remote.read()
            writer.transport.abort()
            return
        if mode == "slow":
            await asyncio.sleep(0.125)
        writer.write(response)
        await writer.drain()
        while block := await remote.read(65536):
            writer.write(block)
            await writer.drain()
    except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError):
        pass
    finally:
        if upstream:
            upstream.close()
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


async def main():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/tls/server.crt", "/tls/server.key")
    server = await asyncio.start_server(handle, "0.0.0.0", 8443, ssl=context)
    async with server:
        await server.serve_forever()


asyncio.run(main())
