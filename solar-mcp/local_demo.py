import asyncio
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    folder = Path(__file__).resolve().parent
    key = secrets.token_hex(24)
    env = {**os.environ, "SOLAR_MCP_KEY": key}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
         "--port", str(port), "--log-level", "warning"],
        cwd=folder, env=env,
    )
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Local server failed to start.")
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                writer.close()
                await writer.wait_closed()
                break
            except OSError:
                await asyncio.sleep(0.2)
        else:
            raise RuntimeError("Local server startup timed out.")

        async with streamablehttp_client(
            f"http://127.0.0.1:{port}/mcp", headers={"x-solar-key": key}
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                print("SolarSaathi local MCP demo")
                print("1. Sun hours   2. Weather   0. Exit")
                while True:
                    choice = input("Choose: ").strip()
                    if choice == "0":
                        break
                    if choice not in ("1", "2"):
                        print("Choose 1, 2 or 0.")
                        continue
                    city = input("City (e.g. Lahore): ").strip()
                    if choice == "1":
                        result = await session.call_tool("get_sun_hours", {"city": city})
                    else:
                        day = input("Survey date (YYYY-MM-DD): ").strip()
                        result = await session.call_tool(
                            "get_weather", {"city": city, "survey_date": day}
                        )
                    for item in result.content:
                        print(getattr(item, "text", str(item)))
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


if __name__ == "__main__":
    asyncio.run(main())
