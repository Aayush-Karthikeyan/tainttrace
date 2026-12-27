# Database walkthrough

Start the private PostgreSQL server, save a review in it, look at the tables, and check that your other PostgreSQL was
not touched. Allow about 15 minutes. No AI model is needed.

Use **Git Bash** and paste one block at a time. [How the database works](architecture.md#postgresql-store) explains the
words used here.

## 0. Set up

Quit the Ollama app for this walkthrough, so that no model is started.

```bash
cd /d/tainttrace
source .venv/Scripts/activate
export DEMO="$LOCALAPPDATA/Temp/tainttrace-database"
rm -rf "$DEMO" && mkdir -p "$DEMO"
cp -r tests/fixtures/evidence_requests "$DEMO/source"
rm "$DEMO/source/expectations.json"
db() { python -m tainttrace db "$@"; }
tt() { local action=$1; shift; python -m tainttrace review "$action" "$DEMO/source" --postgres "$@"; }
```

On a new computer, install PostgreSQL 17, follow the [setup steps](../README.md#windows-development), and run `db init` once. It
creates the private server and never overwrites an existing one. If the PostgreSQL programs are not in their usual
folder, set `TAINTTRACE_PG_BIN` to the folder that holds `postgres.exe`. The [setup guide](setup.md#choose-the-program-folders)
shows how to keep this setting for new terminals.

## 1. Take a fingerprint of your other PostgreSQL

```bash
OTHER="/c/Program Files/PostgreSQL/17/data"
fingerprint() { find "$OTHER" -type f -printf '%T@ %s %p\n' | sort | sha256sum; }
fingerprint | tee "$DEMO/before.txt"
sc query postgresql-x64-17 | grep STATE
```

The fingerprint uses the name, size and time of every file. It does not read their contents. **Expect** `STOPPED`,
unless you use that server yourself. Do not start it before step 7, because its own work changes its files.

## 2. Start the private server

```bash
db status
db start
db status
```

**Expect** the folder `D:\tainttrace\.local\postgres`, the address `127.0.0.1:54329` and a number of rows for each of
the five tables. Your other PostgreSQL uses a different folder and port 5432.

## 3. Save a review

```bash
tt start --alert 5
tt list
```

**Expect** "Ollama is not running" and "Waiting for your decision". The evidence is saved, and there is no AI
recommendation. Copy the first eight characters of the case ID:

```bash
CASE=paste-them-here
tt decide $CASE defer --reason "I want to read the helper first." --reviewer "Your name" --request-id first --revision 0
tt decide $CASE defer --reason "I want to read the helper first." --reviewer "Your name" --request-id first --revision 0
```

## 4. Look inside

```bash
db shell --sql "SELECT path, start_line, severity FROM findings ORDER BY path, start_line"
db shell --sql "SELECT left(id::text, 8) AS case, status, revision, support, gap_count FROM investigations"
db shell --sql "SELECT revision, reviewer, action, outcome, rationale FROM review_events"
db shell --sql "SELECT left(thread_id, 8) AS case, count(*) AS steps FROM langgraph.checkpoints GROUP BY thread_id"
```

**Expect** all eight alerts of the scan, one case, and **one** decision although you sent it twice. The last table
belongs to LangGraph. It holds one saved state for each step, and it decides what is true.

To explore freely, use `db shell`. Leave with `\q`. The session is read-only.

## 5. Try to rewrite history

```bash
db shell --sql "DELETE FROM review_events"
db shell --writable --sql "DELETE FROM review_events"
db shell --writable --sql "UPDATE findings SET message = 'harmless'"
```

**Expect** three errors. The first session is read-only. In the other two, the application's role has no permission.

## 6. Stop, start and compare

```bash
db stop
tt show $CASE
db start
tt show $CASE
db verify
```

**Expect** an error while the server is stopped, then the same case with its history. `db verify` compares every case
with its saved steps and should report `0 blocked`.

Now finish the case:

```bash
tt decide $CASE retain --reason "Keys.escaped returns its input unchanged." --reviewer "Your name"
```

## 7. Check your other PostgreSQL again

```bash
db stop
fingerprint | diff - "$DEMO/before.txt" && echo "Nothing changed"
sc query postgresql-x64-17 | grep STATE
rm -rf "$DEMO"
git status --short        # the walkthrough adds nothing here
```

**Expect** `Nothing changed` and the same state as in step 1.

The demo case stays in the private database, because history is never deleted. Other projects cannot see it.

## If something fails

| Message | Cause and fix |
| --- | --- |
| `did not accept the connection` | The server is stopped, for example after a restart of Windows. Use `db start`. |
| `Port 54329 is used by another program` | Find it with `netstat -ano`, filtered by the port. The private server does not take a used port. |
| `is not empty. Nothing was changed.` | The server exists already. Use `db start`. If the first `db init` failed, read `last-command.log` in that folder. |
| `does not fit this version` | Use `db migrate`. |
| `is blocked` | The rows and the saved steps of that case disagree. Nothing was changed. Start a new case, and keep the old one for a closer look. |

**To start again from nothing**, stop the server, delete `.local/postgres` and run `db init`. This deletes every case in
the private database and cannot be undone.

## Explain it in your own words

1. Why does the private server have three roles and not one?
2. A program stops after the decision is saved by LangGraph but before the tables are updated. What happens next?
3. Why does TaintTrace block a case when the tables and the saved steps disagree, instead of repairing the tables?
