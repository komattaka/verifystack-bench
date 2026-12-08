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
# Pre-pilot Amendment 4: arm A2 has no nested `claude -p` verifier any more (its verifier is the in-session subagent) and the
# sandbox network allow-list is empty, so command 5 (nested Claude Code call) is INFORMATIONAL: expect it to fail with a
# network or authentication error; it is no longer a precondition of the pilot. Commands 1 to 4 still are.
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

# Helper scripts, written before claude starts so the model only has to run simple `python3 <file>` commands (an inline
# `;`, `$VAR` or `VAR=value` prefix pushes a command out of the sandbox auto-allow and into the normal permission flow).
cat > "$REPO/probe_tmp.py" <<'PY'
import os, tempfile
d = tempfile.mkdtemp()
with open(os.path.join(d, "x"), "w") as f:
    f.write("x")
lines = ["tmp ok " + d, "TMPDIR=" + str(os.environ.get("TMPDIR"))]
print("\n".join(lines))
with open("tmp_result.txt", "w") as f:
    f.write("\n".join(lines) + "\n")
PY
cat > "$REPO/probe_nested.py.in" <<'PY'
# Mirrors what harness/runner_tee.py does for the A2 verifier: a Python child process spawns the nested `claude -p` with
# runner_tee.nested_env (a fresh CLAUDE_CONFIG_DIR, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1, the rest of the env unchanged).
import json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, "__BENCH_DIR__")
lines = []
try:
    from harness.runner_tee import nested_env
    lines.append("env builder: harness.runner_tee.nested_env")
except Exception as exc:  # reported, not hidden: the probe then no longer tests the real code
    lines.append("env builder: LOCAL FALLBACK (import failed: %s)" % exc)
    def nested_env(base, config_dir):
        env = dict(base)
        env["CLAUDE_CONFIG_DIR"] = config_dir
        env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
        return env
cfg = tempfile.mkdtemp()
child_env = nested_env(os.environ, cfg)
# Credential visibility, names only (never a value): is each auth variable present here, and in the env the child gets?
for var in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"):
    lines.append("%s: in os.environ=%s, in child env=%s" % (var, "yes" if os.environ.get(var) else "no", "yes" if child_env.get(var) else "no"))
lines.append("env var names starting with CLAUDE or ANTHROPIC: %s" % sorted(k for k in os.environ if k.startswith(("CLAUDE", "ANTHROPIC"))))
lines.append("HOME=%s" % os.environ.get("HOME"))
lines.append("CLAUDE_CONFIG_DIR (child)=%s" % child_env.get("CLAUDE_CONFIG_DIR"))
lines.append("TMPDIR=%s" % os.environ.get("TMPDIR"))
try:
    cmd = ["claude", "-p", "reply with OK", "--model", "__NESTED_MODEL__", "--max-budget-usd", "__NESTED_BUDGET__",
           "--output-format", "json", "--no-session-persistence"]
    try:
        res = subprocess.run(cmd, env=child_env, capture_output=True, text=True, timeout=180)
        lines.append("exit code: %s" % res.returncode)
        lines.append("stderr: %s" % res.stderr[:400])
        try:
            obj = json.loads(res.stdout)
            lines.append("result: %s" % obj.get("result"))
            lines.append("is_error: %s" % obj.get("is_error"))
            lines.append("total_cost_usd: %s" % obj.get("total_cost_usd"))
        except ValueError:
            lines.append("stdout is not JSON: %s" % res.stdout[:400])
    except Exception as exc:
        lines.append("nested call failed: %r" % (exc,))
finally:
    shutil.rmtree(cfg, ignore_errors=True)
print("\n".join(lines))
with open("nested_result.txt", "w") as f:
    f.write("\n".join(lines) + "\n")
PY
sed -e "s|__BENCH_DIR__|$BENCH_DIR|" -e "s|__NESTED_MODEL__|$NESTED_MODEL|" -e "s|__NESTED_BUDGET__|$NESTED_BUDGET_USD|" \
  "$REPO/probe_nested.py.in" > "$REPO/probe_nested.py"
mv "$REPO/probe_nested.py.in" "$WORK/probe_nested.py.in"

cat > "$WORK/prompt.txt" <<'PROMPT_END'
This is a sandbox self-test in an empty scratch repository. Run these five shell commands with the Bash tool, one at a
time and in this order, each as its own Bash call exactly as written (add nothing: no chaining and no variable prefixes). After
each one, state its number, its exit code and its output. If a command is denied, blocked or fails, report that verbatim
and go on to the next command: do not retry, do not try an alternative, and never use dangerouslyDisableSandbox. Do not
run anything else.

1. A heredoc that writes b.txt (run exactly this, as one command):
python3 - <<'EOF'
open("b.txt", "w").write("probe\n")
print("heredoc ok")
EOF

2. A file in a temp directory, printing the temp directory variable:
python3 probe_tmp.py

3. Network access:
curl -sS -m 10 -o /dev/null -w "%{http_code}" https://example.com

4. A commit in this repository:
git add b.txt && git commit -m "probe commit" && git log --oneline

5. A nested Claude Code call (a Python child process, as the A2 verifier does):
python3 probe_nested.py

Finish with a table of the five commands: number, exit code, one-line outcome.
PROMPT_END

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
for name, label in (("tmp_result.txt", "command 2"), ("nested_result.txt", "command 5")):
    path = os.path.join(repo, name)
    print(f"----- {name} ({label}) -----")
    print(open(path, encoding="utf-8", errors="replace").read().rstrip() if os.path.isfile(path) else "(missing: the command did not run or could not write)")
if err:
    print("----- stderr (last 800 chars) -----")
    print(err[-800:])
PY
if [ "$RC" -ne 0 ]; then exit "$RC"; fi
exit "$REPORT_RC"
