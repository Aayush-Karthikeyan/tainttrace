"""Run the scripted container demonstration with Docker Compose. No AI model runs in it.

It needs Docker Desktop and Python, and no installed package. It never opens the private database of
the Windows application, and it never deletes the volume with the reviews of the demonstration.
"""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tainttrace.app.event_log import SERVICES as LOG_SERVICES  # noqa: E402
from tainttrace.app.event_log import readable  # noqa: E402
from tainttrace.app.tools import HOST, port_is_free, restrict  # noqa: E402

PORT = 3000
OBSERVABILITY_PORT = 3001
SERVICES = ("db", "migrate", "scripted-model", "api", "worker", "web", "door")
MONITORS = ("prometheus", "grafana", "grafana-door")
# Digests of the Prometheus and Grafana images that the maintainer approved. While one is missing,
# observe-start refuses. The open decision is in docs/phase-6b-security-review.md.
APPROVED_MONITORS: frozenset[str] = frozenset()
BUILT = ("api", "worker", "web")
SECRETS = ("db_admin_password", "db_owner_password", "db_app_password")
TOKEN = "/srv/tainttrace/.local/app/startup-token.txt"
OLDEST_COMPOSE = (2, 24)
OLDEST_DOCKER = 28  # The first version that can keep the host off an internal network.


class ComposeProblem(RuntimeError):
    """The demonstration cannot continue. The message says what to do and holds no secret."""


def docker(*words: str, timeout: int = 60, show: bool = False, env: dict | None = None) -> str:
    """Run Docker. With `show`, its output goes to the terminal instead of the caller."""
    try:
        result = subprocess.run(
            ["docker", *words], cwd=ROOT, env=env, timeout=timeout, text=True, encoding="utf-8",
            errors="replace", stdin=subprocess.DEVNULL,
            stdout=None if show else subprocess.PIPE, stderr=None if show else subprocess.PIPE,
        )  # fmt: skip
    except FileNotFoundError as error:
        raise ComposeProblem("Docker was not found. Install and start Docker Desktop.") from error
    except subprocess.TimeoutExpired as error:
        raise ComposeProblem(f"Docker did not finish `{words[0]}` in time.") from error
    if result.returncode:
        detail = (result.stderr or "").strip().splitlines()
        raise ComposeProblem(f"docker {words[0]} failed. {detail[-1] if detail else ''}".strip())
    return result.stdout or ""


def local_image(reference: str) -> str | None:
    """Get an image ID from Docker without interpreting an engine failure as an absent image."""
    try:
        return docker("image", "inspect", "--format", "{{.Id}}", reference).strip()
    except ComposeProblem as error:
        if not re.search(r"\bno such (image|object)\b", str(error), re.IGNORECASE):
            raise
        return None


@dataclass(frozen=True)
class Demonstration:
    """One Compose project with its own containers, volume and private folder."""

    name: str = "tainttrace"
    home: Path = ROOT / ".local/compose"
    observability: bool = False

    @property
    def token_file(self) -> Path:
        return self.home / "startup-token.txt"

    @property
    def volume(self) -> str:
        return f"{self.name}_database"

    def compose(self, *words: str, **options) -> str:
        # Settings of the terminal must not add another file, profile or project.
        environment = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
        environment |= {"COMPOSE_DISABLE_ENV_FILE": "1"}
        environment |= {"TAINTTRACE_COMPOSE_HOME": self.home.resolve().as_posix()}
        fixed = ["--file", str(ROOT / "compose.yaml")]
        if self.observability:
            fixed += ["--file", str(ROOT / "compose.observability.yaml")]
        fixed += ["--project-name", self.name]
        return docker("compose", *fixed, *words, env=environment, **options)

    def running(self) -> set[str]:
        return set(self.compose("ps", "--services", "--status", "running").split())

    def volume_exists(self) -> bool:
        return self.volume in docker("volume", "ls", "--quiet").split()

    def images(self) -> list[str]:
        return self.compose("config", "--images").split()

    def _private_home(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        restrict(self.home)

    # ---- What the commands do. ----

    def prepare_secrets(self) -> None:
        """Create random passwords once. Existing ones belong to the existing database."""
        folder = self.home / "secrets"
        found = [name for name in SECRETS if (folder / name).is_file()]
        if len(found) == len(SECRETS):
            return
        if found or self.volume_exists():
            raise ComposeProblem(
                f"The passwords in {folder} do not belong to the existing database, or some are "
                "missing. Nothing was changed. Restore the folder, or read the reset steps in "
                "docs/setup.md."
            )
        self._private_home()
        folder.mkdir(exist_ok=True)
        for name in SECRETS:
            file = folder / name
            file.write_text(secrets.token_urlsafe(32), encoding="ascii", newline="\n")
            if os.name != "nt":  # The folder above is private. A container user must read the file.
                file.chmod(0o644)

    def check(self) -> None:
        """Read-only checks. Nothing is started, built or downloaded."""
        system = docker("version", "--format", "{{.Server.Os}} {{.Server.Version}}").split()
        if system[0] != "linux":
            raise ComposeProblem("Switch Docker Desktop to Linux containers.")
        if int(system[1].split(".")[0]) < OLDEST_DOCKER:
            raise ComposeProblem(
                f"Docker {OLDEST_DOCKER} or later is needed for isolated networks. Found {system[1]}."
            )
        version = docker("compose", "version", "--short").strip().removeprefix("v")
        numbers = tuple(int(part) for part in re.findall(r"\d+", version)[:2])
        if numbers < OLDEST_COMPOSE:
            raise ComposeProblem(f"Docker Compose 2.24 or later is needed. Found {version}.")
        problems = []
        for image in sorted(set(self.images())):
            tag, separator, digest = image.partition("@")
            if separator:
                pinned = f"{tag.rsplit(':', 1)[0]}@{digest}"
                pinned_id = local_image(pinned)
                if not pinned_id:
                    problems.append(
                        f"Missing pinned image: {pinned}. Download only it with `docker pull {pinned}`, "
                        f"then run `docker tag {pinned} {tag}`."
                    )
                else:
                    tagged_id = local_image(tag)
                    if tagged_id is not None and tagged_id != pinned_id:
                        message = "Tag points to a different image"
                    elif local_image(image) == pinned_id:
                        # Some engines resolve a combined reference by digest alone.
                        continue
                    else:
                        message = "Missing tag" if tagged_id is None else "Cannot resolve reference"
                    problems.append(
                        f"{message}: {tag}. The pinned image is already local. "
                        f"Run `docker tag {pinned} {tag}`."
                    )
            elif local_image(image) is None:
                service = image.removeprefix("tainttrace-").removesuffix(":local")
                problems.append(
                    f"Missing images: {image}. Build only that service with "
                    f"`docker compose --file compose.yaml build {service}`."
                )
        if problems:
            raise ComposeProblem("\n".join(problems))
        if "door" not in self.running() and not port_is_free(PORT):
            raise ComposeProblem(
                f"{HOST}:{PORT} is in use, probably by the native TaintTrace application. Stop that "
                "program in its own terminal first. Nothing was stopped or started here."
            )
        print(f"Docker {system[1]} with Compose {version} is ready. All images are present.")
        print(f"The website will use http://{HOST}:{PORT}.")

    def build(self) -> None:
        """Build one image after the other. Docker reuses every unchanged step."""
        for service in BUILT:
            print(f"Building {service}.", flush=True)
            self.compose("build", service, timeout=1800, show=True)
        for image in self.images():
            if image.startswith("postgres:"):
                docker("pull", image, timeout=1800, show=True)

    def observe_enable(self) -> None:
        if self.states():
            raise ComposeProblem(
                "Stop the demonstration before applying the observability override."
            )
        self._private_home()
        folder = self.home / "metrics-secrets"
        folder.mkdir(exist_ok=True)
        names = ("api", "worker", "grafana")
        found = {name for name in names if (folder / name).is_file()}
        if found and len(found) != len(names):
            raise ComposeProblem(
                "Restore the missing observability secrets before enabling metrics."
            )
        if not found:
            for name in names:
                path = folder / name
                with path.open("x", encoding="ascii", newline="\n") as stream:
                    stream.write(secrets.token_hex(32) + "\n")
                if os.name != "nt":
                    path.chmod(
                        0o644
                    )  # The enclosing home is private, the container needs to read it.
        self.start()

    def observe_start(self) -> None:
        images = self.compose("--profile", "observability", "config", "--images", "prometheus", "grafana").split()  # fmt: skip
        if not images or not {image.partition("@")[2] for image in images} <= APPROVED_MONITORS:
            raise ComposeProblem(
                "The images of Prometheus and Grafana are not approved yet, so nothing was started. "
                "The open decision is in docs/phase-6b-security-review.md."
            )
        attached = self.compose("ps", "--all", "--quiet", "api", "worker").split()
        if len(attached) != 2 or not all(
            f"{self.name}_metrics-scrape"
            in docker("inspect", "--format", "{{json .NetworkSettings.Networks}}", item)
            for item in attached
        ):
            raise ComposeProblem("Apply the observability override with observe-enable first.")
        if "grafana-door" not in self.running() and not port_is_free(OBSERVABILITY_PORT):
            raise ComposeProblem(f"{HOST}:{OBSERVABILITY_PORT} is already in use.")
        self.compose("--profile", "observability", "up", "--detach", "--no-deps", "--no-build", "--pull", "never", *MONITORS,
                     timeout=120, show=True)  # fmt: skip
        print(f"Open http://{HOST}:{OBSERVABILITY_PORT} once Grafana is ready.")

    def observe_stop(self) -> None:
        self.compose("--profile", "observability", "stop", *MONITORS, timeout=120, show=True)

    def start(self) -> None:
        self.check()
        self.prepare_secrets()
        try:
            self.compose("up", "--detach", "--wait", "--wait-timeout", "180", "--no-build", "--pull", "never",
                         timeout=240, show=True)  # fmt: skip
        except ComposeProblem as error:
            self.status()
            logs = "observe-logs" if self.observability else "logs"
            raise ComposeProblem(
                f"Not every service became healthy. Use `compose.ps1 {logs}`."
            ) from error
        self.token()
        print(f"Open http://{HOST}:{PORT}. This is a scripted demonstration without an AI model.")

    def token(self) -> None:
        """Copy the current token to a private file. It is never printed."""
        if "api" not in self.running():
            raise ComposeProblem("The API is not running, so there is no token. Use `start` first.")
        value = self.compose("exec", "--no-TTY", "api", "cat", TOKEN).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,100}", value):
            raise ComposeProblem("The API has no token yet. Try again in a moment.")
        self._private_home()
        self.token_file.write_text(value, encoding="ascii", newline="\n")
        print(f"Startup token: {self.token_file}")

    def states(self) -> dict[str, dict]:
        text = self.compose("ps", "--all", "--format", "json").strip()
        rows = json.loads(text) if text.startswith("[") else map(json.loads, text.splitlines())
        return {row["Service"]: row for row in rows}

    def status(self) -> None:
        states = self.states()
        for service in SERVICES:
            row = states.get(service)
            text = "not created" if row is None else row["Health"] or row["State"]
            if service == "migrate" and row and row["State"] == "exited":
                text = "finished" if row["ExitCode"] == 0 else f"failed ({row['ExitCode']})"
            print(f"{service:15} {text}")
        print(f"Database volume {self.volume}: {'kept' if self.volume_exists() else 'not created'}")

    def logs(self, service: str | None) -> None:
        """Render application events and preserve Compose's ordering across services."""
        words = [service] if service else []
        for line in self.compose("logs", "--no-color", "--tail", "100", *words).splitlines():
            prefix, divider, payload = line.partition("|")
            container_name = re.sub(r"-\d+$", "", prefix.strip())
            managed = divider and any(
                container_name == name or container_name == f"{self.name}-{name}"
                for name in LOG_SERVICES
            )
            if not managed:
                print(line)
                continue
            try:
                print(readable(json.loads(payload)))
            except (ValueError, KeyError, TypeError, AttributeError):
                print(f"{container_name}: unrecognized application log record")

    def stop(self) -> None:
        """Stop in reverse order and remove the containers. The volume with the reviews stays."""
        # Without its profile, `down` would leave the monitoring services running and still succeed.
        profile = ("--profile", "observability") if self.observability else ()
        self.compose(*profile, "down", timeout=240, show=True)
        self.token_file.unlink(missing_ok=True)
        print(f"Stopped. The volume {self.volume} keeps the reviews.")


def main(words: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    actions = ("check", "build", "start", "status", "token", "logs", "stop", "restart",
               "observe-enable", "observe-start", "observe-stop", "observe-disable", "observe-logs")  # fmt: skip
    parser.add_argument("command", choices=actions)
    parser.add_argument("service", nargs="?", choices=(*SERVICES, *MONITORS), help="only for logs")
    args = parser.parse_args(words)
    try:
        if args.command.startswith("observe-") or args.service in MONITORS:
            parent = Path(os.environ.get("TAINTTRACE_OBSERVABILITY_HOME", ""))
            if not parent.is_absolute() or parent.resolve().is_relative_to(ROOT):
                raise ComposeProblem(
                    "Set TAINTTRACE_OBSERVABILITY_HOME to a private, unsynchronized folder "
                    "outside this checkout."
                )
            home = parent.resolve() / "tainttrace-observe"
            if home.resolve() != home or home.is_symlink() or home.is_junction():
                raise ComposeProblem("The observability working folder must not redirect.")
            demonstration = Demonstration("tainttrace-observe", home, observability=True)
        else:
            demonstration = Demonstration()
        if args.command in ("logs", "observe-logs"):
            demonstration.logs(args.service)
        elif args.command == "restart":
            demonstration.stop()
            demonstration.start()
        elif args.command == "observe-disable":
            demonstration.stop()
        else:
            getattr(demonstration, args.command.replace("-", "_"))()
    except (ComposeProblem, OSError) as error:
        print(f"TaintTrace: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
