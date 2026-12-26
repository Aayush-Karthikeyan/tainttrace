# Review walkthrough

Try the complete review workflow yourself: scan, investigate, stop it halfway, continue, and decide. Allow about 20
minutes. Steps 3 to 5 use `gpt-oss:20b` on your computer and take one to two minutes for each question. The Java files
are test fixtures. Nothing compiles or runs them, and nothing leaves your computer.

The older [manual walkthrough](walkthrough.md) covers the parts underneath: the scanner, the resolver and the first
agent.

Use **Git Bash** and paste one block at a time.

## 0. Set up

Plug in the laptop, close heavy programs and open the Ollama app.

```bash
cd /d/tainttrace
source .venv/Scripts/activate
export DEMO="$LOCALAPPDATA/Temp/tainttrace-review"
rm -rf "$DEMO" && mkdir -p "$DEMO"
cp -r tests/fixtures/evidence_requests "$DEMO/source"
rm "$DEMO/source/expectations.json"
tt() { local action=$1; shift; python -m tainttrace review "$action" "$DEMO/source" --store "$DEMO/cases" "$@"; }
```

`tt` is a short name for the long command. If you open a new terminal, repeat the `cd`, `source`, `export` and `tt`
lines.

## 1. Check that everything is ready

```bash
tt check
```

**Expect** four Java files, "Every Java file can be parsed", and "gpt-oss:20b is installed and unchanged". You need
about 16 GB of free memory the first time.

## 2. List the alerts

```bash
tt alerts
cat -n "$DEMO/source/store/Orders.java"
```

**Expect** eight alerts. Two of them, on lines 36 and 41, say `1 missing part(s)`. Read the Java and decide for yourself
which alerts look dangerous before you ask the model.

## 3. Investigate one alert and stop after the reply

```bash
tt start --alert 5 --pause-after recommend
```

**Expect** `saved: collect_evidence`, then a wait, then `saved: recommend`. The page says "Not finished. Next step:
check_citations". Copy the first eight characters of the case ID:

```bash
CASE=paste-them-here
```

Read the parts in order. **Missing code** comes before the AI recommendation on purpose. Here the tool reports that a
counter called `count` is set somewhere else. The counter has nothing to do with the query, and the tool cannot be sure
of that, so it tells you.

## 4. Continue without the model

Quit Ollama from the Windows tray, then run:

```bash
tt resume $CASE
```

**Expect** `check_citations` and `validate_verdict` within a few seconds, then "Waiting for your decision". The model
was not needed, because its reply was already saved. The recommendation is marked "Unsupported: code that may matter
is missing", even if every quote matches.

## 5. Kill a run in the middle

Open Ollama again. This command starts a case and kills it after 15 seconds, as a power cut would.

```bash
timeout -s KILL 15 python -m tainttrace review start "$DEMO/source" --store "$DEMO/cases" --alert 8
tt list
```

**Expect** `Killed`, and a new case in the list with "Next step: recommend". Its evidence was saved and its question was
not answered yet. If no new case appears, the computer was slow, so use 25 instead of 15.

```bash
FIXED=paste-the-new-case-here
tt resume $FIXED
```

Now the model is asked once. Alert 8 joins two fixed strings and is harmless. If the model also calls it a false alarm
and quotes it correctly, part 5 says "Matches the fixed-text rule" and "A person must still confirm". The case stays
open until you decide.

## 6. Decide

```bash
tt decide $CASE defer --reason "I want to read Keys.escaped first." --reviewer "Your name" --request-id first --revision 0
tt decide $CASE defer --reason "I want to read Keys.escaped first." --reviewer "Your name" --request-id first --revision 0
tt show $CASE
```

**Expect** one entry in the history, not two. The same request was sent twice and counted once.

Now change a file and try to dismiss the alert:

```bash
cp "$DEMO/source/support/Audit.java" "$DEMO/Audit.original"
echo "// changed after the scan" >> "$DEMO/source/support/Audit.java"
tt decide $CASE dismiss --reason "Trying to dismiss against changed files." --reviewer "Your name"
tt show $CASE
```

**Expect** "Rejected, because the source had changed". The evidence is hidden and the case stays open.

Restore the file and make the real decision. `Keys.escaped` returns its input unchanged, so the alert is real.

```bash
cp "$DEMO/Audit.original" "$DEMO/source/support/Audit.java"
tt decide $CASE retain --reason "Keys.escaped returns its input unchanged." --reviewer "Your name"
tt decide $CASE dismiss --reason "Changing my mind."
tt show $CASE
```

**Expect** "Kept open by Your name", then an error, because a closed case cannot be changed. The history has three
entries and includes the rejected attempt.

## 7. See what one unreadable file does

```bash
echo 'class Broken { void run( }' > "$DEMO/source/support/Broken.java"
tt check
tt alerts
rm "$DEMO/source/support/Broken.java"
```

**Expect** every alert to show a missing part, although none of them uses the broken file. This is a
[known limitation](architecture.md#one-unreadable-file).

## 8. Clean up

```bash
rm -rf "$DEMO"
git status --short        # the walkthrough adds nothing here
```

Cases for your own projects are saved in `.local/method-reviews/`, which Git ignores. They contain source text.

## If something fails

| Message | Cause and fix |
| --- | --- |
| `Ollama is not running` | Open the Ollama app, then use `tt start` again. The earlier case stays open without a recommendation. |
| `There is not enough free memory` | Close programs. The model needs about 16 GB free to load. |
| `The model took too long` | Plug in the laptop and close heavy programs, then start a new case. |
| `Another investigation is running` | Wait for it. Only one can use the model at a time. |
| `More than one case starts with` | Paste more characters of the case ID. |

## Explain it in your own words

1. In step 4, why was the model not asked again?
2. In step 5, why did the killed run need one question, when step 4 needed none?
3. Why does alert 8 still wait for you, although a fixed rule recognizes it?
