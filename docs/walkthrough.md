# Manual walkthrough

This covers the parts underneath: the scanner, the resolver, the first agent and the guard. To use the complete workflow,
follow the [review walkthrough](review-walkthrough.md) instead.

Run TaintTrace by hand, one feature at a time. Allow about 30 minutes. Steps 5 and 7 use the local model.
All other steps finish in seconds. The Java files are test fixtures. Nothing compiles or runs them.

Paste each block into **Git Bash** as a whole. A block that starts with `python - <<'PY'` runs until the
closing `PY` line. Line numbers and results below come from a real run. IDs, times and Qwen's wording
will differ.

## 0. Set up

```bash
cd /d/tainttrace
source .venv/Scripts/activate
python --version                       # Python 3.13.x
curl -s localhost:11434/api/version    # needed for steps 5 and 7 only
ollama list                            # must include qwen2.5:7b
```

If `curl` prints nothing, open the Ollama app. No download is needed.

Make a copy of the fixture so you can edit it safely later. Keep it in the Windows temporary folder. Some
sync tools add hard links to new files on a synced drive, and the evidence reader rejects hard-linked
source.

```bash
export DEMO="$LOCALAPPDATA/Temp/tainttrace-demo"
rm -rf "$DEMO"
mkdir -p "$DEMO"
cp -r tests/fixtures/evidence_requests "$DEMO/source"
rm "$DEMO/source/expectations.json"
cat -n "$DEMO/source/store/Orders.java"
cat -n "$DEMO/source/support/Keys.java"
```

Read both files first and decide for yourself which queries look dangerous. The answers are in
`tests/fixtures/evidence_requests/expectations.json`. The model never sees that file.

If you open a new terminal later, repeat the `cd`, `source` and `export DEMO` lines first.

## 1. Scan with Semgrep

```bash
python -m tainttrace scan "$DEMO/source" > "$DEMO/scan.json"
python - <<'PY'
import json, os
report = json.load(open(os.environ["DEMO"] + "/scan.json", encoding="utf-8"))
print("files scanned:", len(report["scanned_paths"]))
for item in report["findings"]:
    print(item["path"], "line", item["start"]["line"], item["rule_id"])
PY
```

**Expect** four files scanned and eight findings, on lines 12, 16, 25, 30, 36, 41, 46 and 51.

**What it shows.** Semgrep matches a pattern: a query built by joining strings. Line 51 joins two fixed
strings and is harmless, yet it is reported too. An alert is a question, not an answer.

## 2. Follow a helper into another file

```bash
python - <<'PY'
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.java_resolution import resolve_call

repository = RepositoryEvidence(Path(os.environ["DEMO"], "source"))
for line in (45, 46):
    result = resolve_call(repository, "store/Orders.java", line)
    print(f"line {line}: {result.call.method} -> {result.status}. {result.reason}")
    if result.target:
        print(result.target.implementation.reference.path)
        print(result.target.implementation.text)
    for child in result.calls:
        print("  inside it:", child.call.method, "->", child.status)
PY
```

**Expect** line 45 to be `resolved` and to print the body of `Keys.number` from `support/Keys.java`. The JDK
methods inside it are `unresolved`, because their source is not here. Line 46, `executeQuery`, is also
`unresolved` and has no body.

**What it shows.** The parser and resolver found the right file without a model. The status says how much
of the call chain was established.

## 3. List the helper candidates

```bash
python - <<'PY'
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.java_resolution import find_candidates

repository = RepositoryEvidence(Path(os.environ["DEMO"], "source"))
for start, end in ((9, 12), (38, 41), (48, 51)):
    span = repository.read_span("store/Orders.java", start, end)
    search = find_candidates(repository, span.reference, ((start, end),), alert=((end, 1), (end, 200)))
    print(f"\nalert on line {end}")
    for item in search.candidates:
        print(f"  line {item.call.line}  {item.label:24} {item.kind:12} may affect alert: {item.relevant}")
PY
```

**Expect** two `project` helpers on line 11, an `unsupported` call on line 40, and an unrelated
`Audit.note` on line 50. Every `executeQuery` is `library`.

**What it shows.** This is the list the application builds for the model. Two calls on one line stay
separate. The labels describe where source can be found. They do not say whether a call is safe.

## 4. Watch the graph without a model

A scripted stand-in replaces Qwen here. You control each move, so you can see what the graph does.

```bash
python - <<'PY'
import json
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.legacy_agent import investigate
from tainttrace.semgrep import scan_directory

root = Path(os.environ["DEMO"], "source")
alert = next(f for f in scan_directory(root).findings if f.start.line == 16)

class Script:
    def __init__(self, *moves):
        self.moves = iter(moves)
    def respond(self, context, *, timeout):
        print("can select:", [(c.candidate_id, c.call) for c in context.helper_candidates])
        print("message   :", context.rejected_request)
        move = next(self.moves)
        print("plays     :", move["kind"], move.get("candidate_id", ""), "\n")
        return json.dumps(move)

review = dict(kind="propose_verdict", verdict="NEEDS_REVIEW", explanation="Too early.", citations=[])
def play(title, *moves):
    print("=====", title)
    result = investigate(alert, RepositoryEvidence(root), snapshot_id="walkthrough", model=Script(*moves))
    print("ended with:", result.termination_reason, "| evidence:", [e.span.reference.path for e in result.evidence], "\n")

select = lambda name: dict(kind="select_helper", candidate_id=name)
play("Early verdict is handed back once", review, select("C2"), review)
play("Library call is refused once, then the helper is read", select("C1"), select("C2"), review)
play("Refused twice", select("C1"), select("C1"))
play("An ID that was never offered", select("C9"))
PY
```

**Expect** the first two runs to end with `model_requested_review` after reading `support/Keys.java`. The
others end with `lookup_recovery_exhausted` and `unauthorized_candidate`.

**What it shows.** The model proposes moves and the application decides which ones run.

## 5. Run a live investigation with Qwen

This makes up to three requests on the CPU. Allow one to three minutes.

```bash
python - <<'PY'
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.legacy_agent import investigate
from tainttrace.semgrep import scan_directory

LINE = 46   # try 36 next, then 12
root = Path(os.environ["DEMO"], "source")
alert = next(f for f in scan_directory(root).findings if f.start.line == LINE)
result = investigate(alert, RepositoryEvidence(root), snapshot_id="walkthrough")

names = {c.candidate_id: c.found.label for c in result.candidates}
print("candidates :", {c.candidate_id: (c.found.label, c.found.kind) for c in result.candidates})
print("model calls:", [m.outcome for m in result.model_history])
print("tools      :", [t.operation for t in result.tool_history])
print("helpers read:", [names[c] for c in result.selected_candidates])
for item in result.evidence:
    print(f"\n{item.evidence_id} {item.span.reference.path}\n{item.span.text}")
print("\nproposal   :", result.proposed_verdict)
print("ended with :", result.termination_reason, f"in {result.elapsed_seconds:.0f} s")
PY
```

**Expect** `['returned_for_evidence', 'ok', 'ok']`, then `Keys.number` under `helpers read`, and a
`NEEDS_REVIEW` proposal.

Read that output slowly, because it shows the main finding of Checkpoint 2E.1.

1. `returned_for_evidence` means Qwen judged before reading the helper. The graph handed the verdict back.
2. The next request offered only the missing helper. The graph caused this lookup. Qwen did not decide to
   investigate.
3. Compare the explanation with evidence E2. Qwen may say the helper's code is unavailable while quoting
   it. Retrieval worked and the judgement did not improve.

Change `LINE` to 12 and run it again. In every recorded run the reply reached the 180-token limit and the
result was `model_failure`. The case still goes to review, which is the intended safe outcome.

## 6. Test the verdict safeguards

First use a scripted model that dismisses everything. No inference is involved.

```bash
python - <<'PY'
import json
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.legacy_agent import LegacyReviewWorkflow
from tainttrace.verdict import scan_for_review

root = Path(os.environ["DEMO"], "source")
report, binding = scan_for_review(root)
source = (root / "store/Orders.java").read_text(encoding="utf-8").splitlines()

class DismissEverything:
    def respond(self, context, *, timeout):
        line = context.finding_start
        quote = source[line - 1].strip().removesuffix(";")
        return json.dumps(dict(kind="propose_verdict", verdict="FALSE_POSITIVE", explanation="Looks safe.",
            citations=[dict(evidence_id="E1", line=line, quote=quote)]))

for alert in report.findings:
    record = LegacyReviewWorkflow(RepositoryEvidence(root)).start(
        alert, snapshot_id="walkthrough", scan_binding=binding, model=DismissEverything())
    print(alert.start.line, record.disposition, "|", record.guard.reason)
PY
```

**Expect** only line 51 to show `DISMISSED`. The other seven stay `PENDING`, including the ones that are
harmless.

**What it shows.** The guard ignores confidence. It dismisses only a query made entirely of fixed strings,
because it can prove that from the syntax. Everything else needs a person.

## 7. Save a review and close Python

Now use Qwen again and store the result in SQLite. Python exits when the block ends.

```bash
python - <<'PY'
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.legacy_agent import open_review_workflow
from tainttrace.verdict import scan_for_review

base = Path(os.environ["DEMO"])
report, binding = scan_for_review(base / "source")
alert = next(f for f in report.findings if f.start.line == 36)
with open_review_workflow(RepositoryEvidence(base / "source"), directory=base / "review") as workflow:
    record = workflow.start(alert, snapshot_id="walkthrough", scan_binding=binding)
(base / "id.txt").write_text(record.investigation.investigation_id)
print(record.disposition, "|", record.guard.reason)
print("saved as", record.investigation.investigation_id)
PY
ls -l "$DEMO/review"
```

**Expect** `PENDING`, a guard reason and a file named `checkpoints.sqlite`. The reason varies with Qwen's
reply. `invalid_citation` means it quoted text that does not match the source exactly.

## 8. Restart, inspect and decide

This is a new Python process. It gets the case from the database and does not call the model. To prove
that, quit Ollama from the Windows tray before you run it.

```bash
python - <<'PY'
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.review import ReviewSubmission
from tainttrace.legacy_agent import open_review_workflow

base = Path(os.environ["DEMO"])
case = (base / "id.txt").read_text()
with open_review_workflow(RepositoryEvidence(base / "source"), directory=base / "review") as workflow:
    request = workflow.get(case).request()
    print("alert line :", request.finding.start.line)
    print("proposal   :", request.proposal and request.proposal.verdict)
    print("open questions:", *request.unresolved_questions, sep="\n  - ")
    for item in request.evidence:
        print(f"\n{item.evidence_id} {item.span.reference.path}\n{item.span.text}")
    defer = ReviewSubmission(request_id="demo-1", revision=request.revision, action="defer",
                             rationale="I want to read Keys.escaped first.")
    record = workflow.submit(case, defer)
    record = workflow.submit(case, defer)   # the same request again
    print("\nafter defer:", record.disposition, "| events:", len(record.human_history))
PY
```

**Expect** `PENDING` with one event. Sending the same request twice records it once.

## 9. Change the source, then try to dismiss

```bash
cp "$DEMO/source/support/Audit.java" "$DEMO/Audit.original"
echo "// changed after the scan" >> "$DEMO/source/support/Audit.java"
cat > "$DEMO/decide.py" <<'PY'
import sys
import os
from pathlib import Path
from tainttrace.evidence import RepositoryEvidence
from tainttrace.review import ReviewSubmission
from tainttrace.legacy_agent import open_review_workflow

request_id, action, rationale = sys.argv[1:]
base = Path(os.environ["DEMO"])
case = (base / "id.txt").read_text()
with open_review_workflow(RepositoryEvidence(base / "source"), directory=base / "review") as workflow:
    revision = workflow.get(case).request().revision
    record = workflow.submit(case, ReviewSubmission(
        request_id=request_id, revision=revision, action=action, rationale=rationale))
    print(record.disposition)
    for event in record.human_history:
        print(" ", event.submission.action, "->", event.outcome, "|", event.submission.rationale)
PY
python "$DEMO/decide.py" demo-2 dismiss "Trying to dismiss against changed source."
```

**Expect** `PENDING` and `dismiss -> source_unverified`. The evidence no longer matches the scanned files.

Restore the file and make the real decision. Line 36 uses a helper that returns its input unchanged,
so keep the alert.

```bash
cp "$DEMO/Audit.original" "$DEMO/source/support/Audit.java"
python "$DEMO/decide.py" demo-3 retain "Keys.escaped returns its input unchanged."
```

**Expect** `RETAINED` and three events. The history keeps the deferral and the failed attempt.

## 10. Clean up

```bash
rm -rf "$DEMO"
git status --short        # the walkthrough adds nothing here
```

## If something fails

| Message | Cause and fix |
| --- | --- |
| `No module named tainttrace` | The environment is inactive. Run `source .venv/Scripts/activate`. |
| `model_failure` in step 5 or 7 | Ollama is closed, or the reply hit its output limit. Check `ollama list`, then run it again. The case still goes to review. |
| `model_timeout` | A request took over 90 seconds. Plug in the laptop, close heavy programs and retry. |
| `This investigation is not awaiting review` | The case is already closed. Repeat step 7 for a new one. |

## Explain it in your own words

1. Why does line 51 get dismissed when lines 16, 30 and 46 are also harmless?
2. What would go wrong if a failed lookup counted as evidence of safety?
3. After step 5, was Qwen's evidence good, was its conclusion good, or both? How can you tell?
