"""The small relay behind the published port of the container demonstration. No Docker is needed."""

import asyncio
import importlib.util
import runpy
import socket
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("door", ROOT / "containers/door.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
LARGE = bytes(range(256)) * 12_000  # About 3 MB, far more than one block.


async def through_the_door(website, visit):
    """Run `visit` against a door that leads to `website`, or to a closed port without one."""
    behind = await asyncio.start_server(website or (lambda *_: None), "127.0.0.1", 0)
    address = behind.sockets[0].getsockname()
    if website is None:
        behind.close()
        await behind.wait_closed()
    front = await asyncio.start_server(
        lambda r, w: door.relay(r, w, website=address), "127.0.0.1", 0
    )
    try:
        async with asyncio.timeout(20):
            reader, writer = await asyncio.open_connection(*front.sockets[0].getsockname())
            try:
                return await visit(reader, writer)
            finally:
                writer.close()
    finally:
        front.close()
        behind.close()


def test_every_byte_passes_unchanged_in_both_directions():
    async def website(reader, writer):
        writer.write((await reader.read())[::-1])  # It answers after the end of the request.
        await writer.drain()
        writer.close()

    async def visit(reader, writer):
        writer.write(LARGE)
        writer.write_eof()
        return await reader.read()

    assert asyncio.run(through_the_door(website, visit)) == LARGE[::-1]


def test_one_connection_can_carry_several_requests():
    async def website(reader, writer):
        while line := await reader.readline():
            writer.write(b"answer to " + line)
        writer.close()

    async def visit(reader, writer):
        answers = []
        for number in range(3):
            writer.write(b"%d\n" % number)
            answers.append(await reader.readline())
        return answers

    found = asyncio.run(through_the_door(website, visit))
    assert found == [b"answer to 0\n", b"answer to 1\n", b"answer to 2\n"]


def test_a_missing_website_closes_the_connection():
    async def visit(reader, writer):
        return await reader.read()

    assert asyncio.run(through_the_door(None, visit)) == b""


def test_a_browser_that_goes_away_also_ends_the_connection_to_the_website():
    async def run():
        ended = asyncio.Event()

        async def website(reader, writer):
            try:
                while await reader.read(10):
                    pass
            except OSError:
                pass
            writer.close()
            ended.set()

        async def visit(reader, writer):
            writer.write(b"half a request")
            await writer.drain()
            writer.transport.abort()  # A reset, not a normal end.
            await ended.wait()
            return True

        return await through_the_door(website, visit)

    assert asyncio.run(run())


def test_the_destination_is_fixed_and_is_the_website():
    services = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    assert door.WEBSITE == ("web", 3000) and "web" in services
    assert door.LISTEN[1] == int(services["door"]["ports"][0].rsplit(":", 1)[1])
    text = (ROOT / "containers/door.py").read_text(encoding="utf-8")
    assert "environ" not in text and "argv" not in text and "open(" not in text


def test_the_second_door_leads_only_to_grafana(monkeypatch):
    """The overlay starts the same program with another fixed destination."""
    overlay = yaml.safe_load((ROOT / "compose.observability.yaml").read_text(encoding="utf-8"))
    program = overlay["services"]["grafana-door"]["entrypoint"]
    seen = []

    async def main(destination):
        seen.append(destination)

    monkeypatch.setattr(runpy, "run_path", lambda path: {path: None, "main": main})
    assert program[:3] == ["python", "-I", "-c"] and "/etc/tainttrace/door.py" in program[3]
    exec(compile(program[3], "entrypoint", "exec"), {})
    assert seen == [("grafana", 3000)]


def test_a_door_with_another_destination_passes_the_bytes_there(monkeypatch):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr(door, "LISTEN", ("127.0.0.1", port))

    async def grafana(reader, writer):
        writer.write(b"grafana got " + await reader.read())
        writer.close()

    async def run():
        behind = await asyncio.start_server(grafana, "127.0.0.1", 0)
        front = asyncio.create_task(door.main(behind.sockets[0].getsockname()))
        try:
            async with asyncio.timeout(20):
                while True:
                    try:
                        reader, writer = await asyncio.open_connection("127.0.0.1", port)
                        break
                    except OSError:
                        await asyncio.sleep(0.05)
                writer.write(b"one request")
                writer.write_eof()
                answer = await reader.read()
                writer.close()
                return answer
        finally:
            front.cancel()
            behind.close()

    assert asyncio.run(run()) == b"grafana got one request"
