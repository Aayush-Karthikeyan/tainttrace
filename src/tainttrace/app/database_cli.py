"""Commands for the private PostgreSQL server. They never address any other server."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

import psycopg
import sqlalchemy as sa

from tainttrace.app.cluster import (
    APP,
    HOME,
    HOST,
    NAME,
    PORT,
    Cluster,
    Database,
    DatabaseProblem,
    ignore_inherited_settings,
    port_is_free,
    programs,
    version,
)
from tainttrace.app.records import RecordCopier
from tainttrace.app.schema import check_versions, engine_for, upgrade
from tainttrace.app.store import open_checkpoints


def _status(cluster: Cluster) -> int:
    print(f"Programs: {programs()} ({version(programs())})")
    print(f"Folder:   {cluster.home.resolve()}")
    if not cluster.exists():
        state = "free" if port_is_free(cluster.port) else "USED BY ANOTHER PROGRAM"
        print(f"The private server does not exist yet. Port {cluster.port} is {state}.")
        return 0
    size = sum(item.stat().st_size for item in cluster.home.rglob("*") if item.is_file())
    print(f"Size:     {size / 1024**2:.0f} MiB")
    if not cluster.running():
        print("The private server is stopped.")
        return 0
    print(f"The private server is running on {HOST}:{cluster.port}.")
    engine = engine_for(cluster.database, APP)
    try:
        with engine.connect() as connection:
            check_versions(connection)
            for table in ("scans", "findings", "investigations", "review_events", "jobs"):
                count = connection.execute(sa.text(f"SELECT count(*) FROM tainttrace.{table}"))
                print(f"  {table:15} {count.scalar():6} row(s)")
    finally:
        engine.dispose()
    return 0


def _verify(database: Database) -> int:
    engine = engine_for(database, APP)
    try:
        with open_checkpoints(database) as checkpoints:
            count, blocked = RecordCopier(engine, checkpoints).verify()
    finally:
        engine.dispose()
    print(f"Compared {count} case(s) with their checkpoints. {len(blocked)} blocked.")
    for problem in blocked.values():
        print(f"- {problem}")
    return 1 if blocked else 0


def _shell(cluster: Cluster, writable: bool, statement: str | None) -> int:
    if statement is None:
        print("You are the restricted application role. \\dt lists the tables and \\q leaves.")
        print("Changes are possible." if writable else "This session is read-only.")
    info = cluster.database.conninfo(APP, schema="tainttrace", read_only=not writable)
    ignore_inherited_settings()
    environment = {**os.environ, "PGCLIENTENCODING": "UTF8"}
    words: list[str | Path] = [programs() / "psql", "-X", "-P", "pager=off", info]
    if statement is not None:
        words += ["-c", statement]
    return subprocess.run(words, env=environment).returncode


def main(words: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="tainttrace db", description="Manage the private PostgreSQL server of this project."
    )
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("status", help="show the folder, port, state and number of rows")
    actions.add_parser("init", help="create the private server once, then start it")
    actions.add_parser("start", help="start the private server")
    actions.add_parser("stop", help="stop the private server and keep its data")
    actions.add_parser("migrate", help="bring the tables up to date")
    actions.add_parser("verify", help="compare every case with its checkpoint")
    shell = actions.add_parser("shell", help="open psql as the restricted role, read-only")
    shell.add_argument("--writable", action="store_true", help="to try what the role may do")
    shell.add_argument("--sql", help="run one statement and leave")
    args = parser.parse_args(words)
    cluster = Cluster(HOME, PORT)
    try:
        if args.action == "status":
            return _status(cluster)
        if args.action == "init":
            cluster.create()
            cluster.start()
            cluster.create_roles()
            upgrade(cluster.create_database(NAME))
            print("The private server is ready.")
            return _status(cluster)
        if args.action == "start":
            cluster.start()
            print(f"The private server is running on {HOST}:{PORT}.")
        elif args.action == "stop":
            cluster.stop()
            print("The private server is stopped. Its data is kept.")
        elif args.action == "migrate":
            upgrade(cluster.database)
            print("The tables are up to date.")
        elif args.action == "verify":
            from tainttrace.app.cli import current_database

            return _verify(current_database())
        else:
            return _shell(cluster, args.writable, args.sql)
    except (psycopg.Error, sa.exc.SQLAlchemyError) as error:
        print(f"tainttrace: the database reported {type(error).__name__}.", file=sys.stderr)
        return 1
    except (DatabaseProblem, OSError, subprocess.SubprocessError) as error:
        print(f"tainttrace: {error}", file=sys.stderr)
        return 1
    return 0
