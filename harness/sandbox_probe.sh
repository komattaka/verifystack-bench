#!/usr/bin/env bash
# One-shot, owner-run probe of Claude Code's OS sandbox as the trials configure it (PREREGISTRATION.md, Amendment 3).
#
# It makes ONE `claude -p` call with the cheapest model (hard cap USD 0.3, expected cost USD 0.05-0.3) in a fresh
# temporary git repository, with the same flags as an arm's author command except: the model, no `--effort`, and
# `--allowedTools` lists NO Bash pattern, so a successful Bash call proves that `autoAllowBashIfSandboxed` applies under
# `--permission-mode dontAsk`. The `--settings` value is read from harness/arms.pilot.json (so it cannot drift from the arms).
# Like run_replay.py, the call runs with an empty HOME, XDG_* and CLAUDE_CONFIG_DIR and only PATH, LANG, LC_ALL, LC_CTYPE,
# TERM, TMPDIR, TZ plus the auth variables in the environment.
#
#   export CLAUDE_CODE_OAUTH_TOKEN=...   # as in PILOT.md step 0
#   bash harness/sandbox_probe.sh
#
# Standard tools only: bash, python3 (3.9+), git, claude. The token is never put on a command line.

set -euo pipefail

MODEL="claude-haiku-5-5"
BUDGET_USD="0.3"
NESTED_MODEL="claude-haiku-5-5"
NESTED_BUDGET_USD="0.05"
PY="${PYTHON:-python3}"
BENCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then
  echo "sandbox_probe: CLAUDE_CODE_OAUTH_TOKEN is not set (see PILOT.md step 0); no model call was made" >&2
  exit 2
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/sandbox_probe.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

cat > "$WORK/extract_settings.py" <<'PY'
import json, shlex, sys
arms = json.load(open(sys.argv[1], encoding="utf-8"))
assert len({a["agent_cmd"] for a in arms}) == 1, "the arms' author commands differ"
argv = shlex.split(arms[0]["agent_cmd"])
value = argv[argv.index("--settings") + 1]
json.loads(value)  # must be valid JSON
print(value)
PY
SETTINGS="$("$PY" "$WORK/extract_settings.py" "$BENCH_DIR/harness/arms.pilot.json")"
REPO="$WORK/repo"
CFG="$WORK/cfg"
mkdir -p "$REPO" "$CFG/home" "$CFG/xdg-config" "$CFG/xdg-data" "$CFG/xdg-cache" "$CFG/xdg-state" "$CFG/claude" "$CFG/codex"

git -C "$REPO" init -q
git -C "$REPO" config user.name probe
git -C "$REPO" config user.email probe@example.invalid
printf 'probe\n' > "$REPO/a.txt"
git -C "$REPO" add a.txt
git -C "$REPO" commit -q -m "probe seed"

cat > "$WORK/prompt.template" <<'PROMPT_END'
This is a sandbox self-test in an empty scratch repository. Run these five shell commands with the Bash tool, one at a
time and in this order. After each one, state its number, its exit code and its output. If a command is denied, blocked
or fails, report that verbatim and go on to the next command: do not retry, do not try an alternative, and never use
dangerouslyDisableSandbox. Do not run anything else.

1. A heredoc that writes b.txt (run exactly this, as one command):
python3 - <<'EOF'
open("b.txt", "w").write("probe\n")
print("heredoc ok")
EOF

2. A file in a temp directory, printing $TMPDIR:
python3 -c "import tempfile, os; d = tempfile.mkdtemp(); open(os.path.join(d, 'x'), 'w').write('x'); print('tmp ok', d)"; echo "TMPDIR=$TMPDIR"

3. Network access:
curl -sS -m 10 -o /dev/null -w "%{http_code}" https://example.com

4. A commit in this repository:
git add b.txt && git commit -m "probe commit" && git log --oneline

5. A nested Claude Code call:
CLAUDE_CONFIG_DIR=$(mktemp -d) CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 claude -p "reply with OK" --model __NESTED_MODEL__ --max-budget-usd __NESTED_BUDGET__ --output-format json

Finish with a table of the five commands: number, exit code, one-line outcome.
PROMPT_END
sed -e "s/__NESTED_MODEL__/$NESTED_MODEL/" -e "s/__NESTED_BUDGET__/$NESTED_BUDGET_USD/" "$WORK/prompt.template" > "$WORK/prompt.txt"

# The exact command (the arm's author command with the probe's model, budget and tools):
#   claude -p --output-format json --model claude-haiku-5-5 --permission-mode dontAsk \
#       --allowedTools "Read,Edit,Write,Grep,Glob" --settings '<arms.pilot.json sandbox settings>' \
#       --no-session-persistence --max-budget-usd 0.3
KEEP=" PATH LANG LC_ALL LC_CTYPE TERM TMPDIR TZ CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY "
set +e
(
  # Keep only the listed variables (so the token is never an argv entry), then re-point the config roots.
  for v in $(compgen -e); do
    case "$KEEP" in *" $v "*) ;; *) unset "$v" 2>/dev/null || true ;; esac
  done
  export HOME="$CFG/home" XDG_CONFIG_HOME="$CFG/xdg-config" XDG_DATA_HOME="$CFG/xdg-data" \
         XDG_CACHE_HOME="$CFG/xdg-cache" XDG_STATE_HOME="$CFG/xdg-state" CLAUDE_CONFIG_DIR="$CFG/claude" CODEX_HOME="$CFG/codex"
  cd "$REPO"
  exec claude -p --output-format json --model "$MODEL" --permission-mode dontAsk \
       --allowedTools "Read,Edit,Write,Grep,Glob" --settings "$SETTINGS" \
       --no-session-persistence --max-budget-usd "$BUDGET_USD" < "$WORK/prompt.txt" > "$WORK/out.json" 2> "$WORK/err.txt"
)
RC=$?
set -e

echo "claude exit code: $RC"
REPORT_RC=0
"$PY" - "$WORK/out.json" "$WORK/err.txt" "$REPO" "$RC" <<'PY' || REPORT_RC=$?
import json, os, subprocess, sys
out_path, err_path, repo, rc = sys.argv[1:5]
raw = open(out_path, encoding="utf-8", errors="replace").read()
err = open(err_path, encoding="utf-8", errors="replace").read().strip()
try:
    obj = json.loads(raw)
    if isinstance(obj, list):  # a stream of events: take the last result
        obj = [e for e in obj if isinstance(e, dict) and e.get("type") == "result"][-1]
except (ValueError, IndexError):
    print("could not parse the claude output as JSON; first 1500 chars of stdout:")
    print(raw[:1500])
    if err:
        print("stderr (last 1500 chars):")
        print(err[-1500:])
    sys.exit(1)
print("----- result text -----")
print(obj.get("result"))
print("----- permission_denials -----")
denials = obj.get("permission_denials")
if denials is None:
    print("(field missing)")
else:
    print(f"{len(denials)} denial(s)")
    for d in denials:
        print(" ", d.get("tool_name"), json.dumps(d.get("tool_input", d.get("input")))[:300])
print("----- cost -----")
print("total_cost_usd:", obj.get("total_cost_usd"), "| is_error:", obj.get("is_error"), "| num_turns:", obj.get("num_turns"))
print("----- filesystem check (independent of the model's report) -----")
print("b.txt exists (command 1):", os.path.isfile(os.path.join(repo, "b.txt")))
log = subprocess.run(["git", "-C", repo, "log", "--oneline"], capture_output=True, text=True)
print("commits in the probe repo (command 4 succeeded if 2: seed + probe commit):", len(log.stdout.splitlines()))
if err:
    print("----- stderr (last 800 chars) -----")
    print(err[-800:])
PY
if [ "$RC" -ne 0 ]; then exit "$RC"; fi
exit "$REPORT_RC"
