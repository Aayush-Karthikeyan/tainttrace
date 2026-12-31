"""The published port of the demonstration. It passes bytes to the website and back, nothing else.

On a native Linux host, a container with a published port can also open connections to that host.
This program stands there, so the website does not. It has one fixed destination, reads no request,
keeps nothing, and its container has no password, no source code and no way to the API or database.
"""

import asyncio

LISTEN = ("0.0.0.0", 3000)  # Compose publishes it on 127.0.0.1 of this computer only.
WEBSITE = ("web", 3000)
BLOCK = 64 * 1024


async def _copy(source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
    while data := await source.read(BLOCK):
        target.write(data)
        await target.drain()  # A slow reader slows the sender, so no data piles up here.
    target.write_eof()


async def relay(
    browser: asyncio.StreamReader, answer: asyncio.StreamWriter, website=WEBSITE
) -> None:
    """Connect one browser connection with the website until both sides have finished."""
    writers = [answer]
    try:
        page, request = await asyncio.open_connection(*website)
        writers.append(request)
        async with asyncio.TaskGroup() as both:  # An error on one side also ends the other side.
            both.create_task(_copy(browser, request))
            both.create_task(_copy(page, answer))
    except* OSError:
        pass  # The website is not ready, or one side went away. The browser sees a closed connection.
    finally:
        for writer in writers:
            writer.close()


async def main(destination: tuple[str, int] = WEBSITE) -> None:
    async def forward(browser: asyncio.StreamReader, answer: asyncio.StreamWriter) -> None:
        await relay(browser, answer, destination)

    server = await asyncio.start_server(forward, *LISTEN)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
