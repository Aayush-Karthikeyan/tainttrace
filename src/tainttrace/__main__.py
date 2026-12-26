import argparse
import sys
from pathlib import Path

from tainttrace import review_cli
from tainttrace.semgrep import ScanError, parse_semgrep_json, scan_directory


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan and review local Java source.")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser(
        "scan", help="scan an authorized directory using the local Java rule"
    )
    scan.add_argument("directory", type=Path, help="a local, authorized Java source snapshot")
    parse = commands.add_parser("parse", help="normalize a saved Semgrep JSON report")
    parse.add_argument("report", type=Path, help="a Semgrep JSON report")
    review_cli.add_arguments(
        commands.add_parser("review", help="investigate alerts and record your decisions")
    )
    commands.add_parser("db", help="manage the private PostgreSQL database")
    if sys.argv[1:2] == ["app"]:
        from tainttrace.app import cli

        return cli.main(sys.argv[2:])
    if sys.argv[1:2] == ["db"]:
        try:
            from tainttrace.app import database_cli
        except ImportError:
            print(f"tainttrace: {review_cli.DATABASE_MISSING}", file=sys.stderr)
            return 1
        return database_cli.main(sys.argv[2:])
    arguments = parser.parse_args()
    if arguments.command == "review":
        return review_cli.run(arguments)

    try:
        if arguments.command == "scan":
            report = scan_directory(arguments.directory)
        else:
            report = parse_semgrep_json(arguments.report.read_bytes())
    except (ScanError, OSError) as error:
        print(f"tainttrace: {error}", file=sys.stderr)
        return 1
    print(report.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
