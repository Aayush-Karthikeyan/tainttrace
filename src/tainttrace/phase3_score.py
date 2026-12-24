"""Score saved Phase 3 rows against labels. This is the only Phase 3 module that reads them."""

import argparse
import random
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from math import comb, sqrt
from pathlib import Path
from statistics import median

from tainttrace.benchmark import load_labels
from tainttrace.evaluation import score_cases
from tainttrace.experiment import read_json, write_json
from tainttrace.findings import Finding
from tainttrace.java_resolution import find_candidates
from tainttrace.phase3 import ARMS, Development, _source_text
from tainttrace.verdict import _literal_query

VIEWS = ("proposed", "cited", "supported", "accepted")  # The last two exist only for arm E.
# Phase 3.2: at most one vulnerable alert in this many may be proposed for dismissal.
STAGE_LIMITS = {"development": 6, "validation": 10}
_NO_ARGUMENTS = re.compile(r"[^{(]*\(\s*\)")


def wilson(successes: int, total: int, z: float = 1.959964) -> tuple[float, float] | None:
    if not total:
        return None
    share = successes / total
    centre = share + z * z / (2 * total)
    margin = z * sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return max(0.0, (centre - margin) / scale), min(1.0, (centre + margin) / scale)


def mcnemar_exact(first_only: int, second_only: int) -> float:
    """Two-sided exact p value from the two discordant counts."""
    total = first_only + second_only
    if not total:
        return 1.0
    tail = sum(comb(total, k) for k in range(min(first_only, second_only) + 1))
    return min(1.0, 2 * tail / 2**total)


def family_bootstrap(
    outcomes: Sequence[tuple[str, bool]], *, draws: int = 2000, seed: int = 42
) -> tuple[float, float] | None:
    """Percentile interval for a rate, resampling whole case families."""
    families: dict[str, list[bool]] = {}
    for family, value in outcomes:
        families.setdefault(family, []).append(value)
    if not families:
        return None
    groups = list(families.values())
    rng = random.Random(seed)
    rates = []
    for _ in range(draws):
        sample = [value for group in rng.choices(groups, k=len(groups)) for value in group]
        rates.append(sum(sample) / len(sample))
    rates.sort()
    return rates[int(0.025 * draws)], rates[int(0.975 * draws) - 1]


def takes_arguments(declaration: str) -> bool:
    """The pre-registered test for a helper that can carry data into the query."""
    return not _NO_ARGUMENTS.match(declaration)


def reachable_helpers(data: Development, finding: Finding) -> bool:
    """Whether any relevant project helper with arguments is callable from the reported file."""
    lines = len(_source_text(data.repository, finding).splitlines())
    reference = data.repository.read_span(
        finding.path, finding.start.line, finding.end.line
    ).reference
    search = find_candidates(
        data.repository,
        reference,
        ((1, lines),),
        alert=(
            (finding.start.line, finding.start.col),
            (finding.end.line, finding.end.col),
        ),
    )
    source = _source_text(data.repository, finding).splitlines()
    return any(
        item.kind == "project"
        and item.relevant
        and not re.search(rf"\b{item.call.method}\s*\(\s*\)", source[item.call.line - 1])
        for item in search.candidates
    )


def read_helpers(row: dict) -> tuple[bool, bool]:
    """Whether D read any helper, and one that takes arguments."""
    texts = [
        record["span"]["text"] for record in row["state"]["evidence"] if record["helper_level"] > 0
    ]
    return bool(texts), any(takes_arguments(text) for text in texts)


def citation_problem(row: dict) -> str | None:
    """Name the first citation fault of a single-prompt reply, separately from its verdict."""
    if row["arm"] == "E":
        return None if row["supported"] else row["reason"]
    if "proposal" not in row:
        return row["reason"]
    context = row["calls"][0]["context"]
    sources = {item["evidence_id"]: item for item in context["evidence"]}
    if not row["proposal"]["citations"]:
        return "no_citations"
    alert = False
    for item in row["proposal"]["citations"]:
        record = sources.get(item["evidence_id"])
        if record is None:
            return "unknown_evidence_id"
        lines = {int(number): text for number, text in record["lines"].items()}
        if item["quote"] not in lines.get(item["line"], ""):
            if any(item["quote"] in text for text in lines.values()):
                return "quote_on_other_line"
            joined = " ".join(" ".join(lines[number] for number in sorted(lines)).split())
            return "joined_lines" if " ".join(item["quote"].split()) in joined else "misquoted"
        alert |= (
            record["helper_level"] == 0
            and context["finding_start"] <= item["line"] <= context["finding_end"]
        )
    return None if alert else "alert_line_not_cited"


def reasoning_and_citations(rows: Mapping[int, dict], truth: Mapping[str, bool]) -> dict:
    """Cross the correctness of each decisive verdict with its citation fault."""
    table: Counter = Counter()
    for row in rows.values():
        if row["proposed"] in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
            right = (row["proposed"] == "TRUE_POSITIVE") == truth[row["finding_id"]]
            answer = "correct" if right else "wrong"
        else:
            answer = "undecided" if row["proposed"] else "no_reply"
        table[f"{answer}/{citation_problem(row) or 'valid_citation'}"] += 1
    return dict(sorted(table.items()))


def method_gate(
    rows: Mapping[int, dict], truth: Mapping[str, bool], total: int, stage: str = "development"
) -> dict:
    """Apply the thresholds frozen in the Phase 3.2 protocol to supported verdicts."""
    safe = [row for row in rows.values() if not truth[row["finding_id"]]]
    vulnerable = [row for row in rows.values() if truth[row["finding_id"]]]
    result: dict = {
        "stage": stage,
        "alerts": len(rows),
        "safe": len(safe),
        "vulnerable": len(vulnerable),
    }
    for view in VIEWS:
        result[view] = {
            "decisive": sum(
                row[view] in ("TRUE_POSITIVE", "FALSE_POSITIVE") for row in rows.values()
            ),
            "safe_identified": sum(row[view] == "FALSE_POSITIVE" for row in safe),
            "vulnerable_dismissed": sum(row[view] == "FALSE_POSITIVE" for row in vulnerable),
        }
    supported = result["supported"]
    result["checks"] = {
        "complete": len(rows) == total,
        "coverage": 2 * supported["decisive"] >= len(rows),
        "safe": bool(safe) and 3 * supported["safe_identified"] >= len(safe),
        "vulnerable": STAGE_LIMITS[stage] * supported["vulnerable_dismissed"] <= len(vulnerable),
    }
    result["passed"] = all(result["checks"].values())
    return result


def _dismissed(rows: Mapping[int, dict], view: str) -> set[str]:
    return {row["finding_id"] for row in rows.values() if row[view] == "FALSE_POSITIVE"}


def _arm_summary(data, mapping, labels, families, rows: dict[int, dict]) -> dict:
    result: dict = {
        "alerts": len(rows),
        "reasons": dict(Counter(r["reason"] for r in rows.values())),
    }
    for view in VIEWS:
        if not all(view in row for row in rows.values()):
            continue
        dismissed = _dismissed(rows, view)
        score = score_cases(mapping, labels, dismissed)
        kept = [
            (case.case_id, all(item.id in dismissed for item in case.findings))
            for case in mapping.cases
            if case.status == "scanned" and case.findings and labels[case.case_id]
        ]
        wrong = [(families[case_id], value) for case_id, value in kept]
        count = sum(value for _, value in wrong)
        result[view] = {
            "verdicts": dict(Counter(str(r[view]) for r in rows.values())),
            "dismissed_alerts": len(dismissed),
            "wrong_dismissals": count,
            "true_positives_found": len(wrong),
            "wrong_dismissal_wilson95": wilson(count, len(wrong)),
            "wrong_dismissal_family_bootstrap95": family_bootstrap(wrong),
            "false_positives_removed": score.tn,
            "queue": {key: getattr(score, key) for key in ("tp", "fp", "tn", "fn")},
            "decision_coverage": sum(
                r[view] in ("TRUE_POSITIVE", "FALSE_POSITIVE") for r in rows.values()
            ),
        }
    calls = [call for row in rows.values() for call in row["calls"]]
    result["model_calls"] = len(calls)
    result["median_seconds"] = median(row["seconds"] for row in rows.values()) if rows else None
    result["transmitted_bytes"] = sum(call["context_bytes"] for call in calls)
    result["input_tokens"] = sum(call.get("prompt_eval_count") or 0 for call in calls)
    result["output_tokens"] = sum(call.get("eval_count") or 0 for call in calls)
    result["truncated"] = sum(bool(row.get("truncated")) for row in rows.values())
    return result


def summarize(
    data: Development,
    directory: Path,
    labels: Mapping[str, bool],
    mapping,
    stage: str = "development",
) -> dict:
    families = {case.case_id: case.family for case in data.manifest.development}
    by_key: dict[tuple[int, str], dict[int, dict]] = {}
    for path in sorted(directory.glob("r*-*-*.json")):
        row = read_json(path)
        by_key.setdefault((row["repeat"], row["arm"]), {})[row["index"]] = row
    summary: dict = {"configuration": read_json(directory / "configuration.json"), "arms": {}}
    for (repeat, arm), rows in sorted(by_key.items()):
        summary["arms"][f"r{repeat}-{arm}"] = _arm_summary(data, mapping, labels, families, rows)
    summary["scanner_only"] = score_cases(mapping, labels).model_dump(mode="json")
    # The guard's syntax rule applied to every alert with no model at all.
    literal = 0
    for finding in data.findings:
        lines = _source_text(data.repository, finding).splitlines()
        citations = [
            (number, lines[number - 1].strip())
            for number in range(finding.start.line, finding.end.line + 1)
        ]
        raw = data.repository._read_file(finding.path)
        literal += _literal_query(raw, finding, citations)
    summary["syntax_rule_alone_dismissals"] = literal
    reachable = {
        index for index, finding in enumerate(data.findings) if reachable_helpers(data, finding)
    }
    for (repeat, arm), rows in sorted(by_key.items()):
        if arm != "D":
            continue
        read = {index: read_helpers(row) for index, row in rows.items()}
        summary.setdefault("gate", {})[f"r{repeat}"] = {
            "any_helper_read": sum(value[0] for value in read.values()),
            "argument_helper_read_where_reachable": sum(
                read[index][1] for index in reachable if index in read
            ),
            "reachable": len(reachable),
            "returned_verdicts": sum(bool(r["state"]["returned_proposals"]) for r in rows.values()),
        }
    first = {arm: by_key.get((1, arm), {}) for arm in ARMS}
    truth = {
        finding.id: labels[case.case_id] for case in mapping.cases for finding in case.findings
    }
    summary["reasoning_and_citations"] = {
        f"r{repeat}-{arm}": reasoning_and_citations(rows, truth)
        for (repeat, arm), rows in sorted(by_key.items())
        if arm in ("C", "R", "E")
    }
    summary["method_gate"] = {
        f"r{repeat}-E": method_gate(rows, truth, len(data.findings), stage)
        for (repeat, arm), rows in sorted(by_key.items())
        if arm == "E"
    }
    pairs = {}
    for left, right in (("B", "C"), ("C", "D"), ("D", "R")):
        shared = first[left].keys() & first[right].keys()
        if not shared:
            continue

        def correct(row: dict) -> bool:
            wanted = "TRUE_POSITIVE" if truth[row["finding_id"]] else "FALSE_POSITIVE"
            return row["cited"] == wanted

        only_left = sum(correct(first[left][i]) and not correct(first[right][i]) for i in shared)
        only_right = sum(correct(first[right][i]) and not correct(first[left][i]) for i in shared)
        pairs[f"{left}-{right}"] = {
            "alerts": len(shared),
            f"only_{left}_correct": only_left,
            f"only_{right}_correct": only_right,
            "mcnemar_p": mcnemar_exact(only_left, only_right),
        }
    summary["paired_cited_correctness"] = pairs
    changes = {}
    for arm in ARMS:
        runs = [rows for (_, name), rows in by_key.items() if name == arm]
        if len(runs) > 1:
            shared = set.intersection(*(set(rows) for rows in runs))
            changes[arm] = {
                "alerts": len(shared),
                "changed": sum(len({rows[i]["cited"] for rows in runs}) > 1 for i in shared),
            }
    summary["verdict_changes"] = changes
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--dataset", type=Path, default=Path("datasets/benchmarkjava"))
    parser.add_argument("--scanner", type=Path, default=Path("artifacts/benchmark-scanner.json"))
    parser.add_argument("--stage", choices=STAGE_LIMITS, default="development")
    args = parser.parse_args()
    from tainttrace.benchmark_run import BenchmarkRun

    data = Development(args.dataset, args.scanner)
    mapping = BenchmarkRun.model_validate_json(args.scanner.read_bytes()).mapping
    summary = summarize(data, args.directory, load_labels(args.dataset), mapping, args.stage)
    write_json(args.directory / "summary.json", summary)
    for name, arm in summary["arms"].items():
        cited = arm["cited"]
        print(
            name,
            f"alerts={arm['alerts']} decisions={cited['decision_coverage']}",
            f"dismissed={cited['dismissed_alerts']} wrong_cases={cited['wrong_dismissals']}",
            f"median={arm['median_seconds']:.0f}s reasons={arm['reasons']}",
        )
    print("gate", summary.get("gate") or summary["method_gate"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
