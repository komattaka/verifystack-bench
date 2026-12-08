"""Amendment 3: trials run in Claude Code's OS sandbox. No model is ever called here: `claude` is a fake script."""

import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness import render_arms, runner_tee
from harness.judge.common import BENCH_ROOT
from tests.test_cost import init_repo

ARMS = BENCH_ROOT / "harness" / "arms.pilot.json"
PROBE = BENCH_ROOT / "harness" / "sandbox_probe.sh"
LOCAL = {"MODEL_AUTHOR": "author-model-x", "EFFORT_AUTHOR": "high", "AUTHOR_MAX_USD": "1.00",
         "BENCH_DIR": "/opt/bench", "VERIFYSTACK_DIR": "/opt/verifystack"}  # fmt: skip

EXPECTED_SETTINGS = {
    "sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False, "failIfUnavailable": True,
                "network": {"allowedDomains": []}},
    "permissions": {"deny": ["Bash(rm -rf *)", "Bash(curl *)", "Bash(wget *)", "Bash(sudo *)", "Bash(ssh *)", "Bash(git push *)"]},
}  # fmt: skip

FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, sys
rec = {"argv": sys.argv[1:], "cwd": os.getcwd(), "stdin": sys.stdin.read(),
       "env": {k: os.environ.get(k) for k in ("HOME", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "LEAK_ME",
                                               "XDG_CONFIG_HOME", "CODEX_HOME", "TMPDIR", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC")}}
rec["files"] = {n: open(n).read() for n in sorted(os.listdir(".")) if os.path.isfile(n)}
rec["dirs"] = {k: os.path.isdir(rec["env"][k] or "") for k in ("HOME", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "CODEX_HOME")}
open(os.path.join(os.environ["TMPDIR"], "claude.json"), "w").write(json.dumps(rec))
sys.stdout.write(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "1 ok", "num_turns": 2,
                             "total_cost_usd": 0.0123, "permission_denials": []}))
"""


def rendered_arms():
    return render_arms.render(json.loads(ARMS.read_text(encoding="utf-8")), LOCAL)


def fake_claude_dir(tmp: Path) -> Path:
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "claude"
    exe.write_text(FAKE_CLAUDE, encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return bin_dir


class ArmSandboxSettingsTest(unittest.TestCase):
    def test_both_arms_carry_the_same_sandbox_settings(self):
        template = json.loads(ARMS.read_text(encoding="utf-8"))
        self.assertEqual(template[0]["agent_cmd"], template[1]["agent_cmd"])
        for arm in rendered_arms():
            argv = shlex.split(arm["agent_cmd"])
            self.assertEqual(argv.count("--settings"), 1)
            self.assertEqual(json.loads(argv[argv.index("--settings") + 1]), EXPECTED_SETTINGS)

    def test_fallback_allowed_tools_and_mode_are_kept(self):
        for arm in rendered_arms():
            argv = shlex.split(arm["agent_cmd"])
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
            allowed = argv[argv.index("--allowedTools") + 1].split(",")
            for item in ("Read", "Edit", "Write", "Grep", "Glob", "Agent", "Bash(python3 *)", "Bash(git *)", "Bash(cd *)"):
                self.assertIn(item, allowed)

    def test_settings_survive_the_shell_run_replay_uses(self):
        """run_replay.py runs agent_cmd with `subprocess.Popen(cmd, shell=True)`: render, run it the same way with a fake `claude`
        on PATH and parse the argv the fake received."""
        for arm in rendered_arms():
            with tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                log = tmp / "claude.json"
                env = dict(os.environ, PATH=str(fake_claude_dir(tmp)) + os.pathsep + os.environ["PATH"], TMPDIR=str(tmp))
                res = subprocess.run(arm["agent_cmd"], shell=True, cwd=str(tmp), env=env, input="task", capture_output=True, text=True, check=False)
                self.assertEqual(res.returncode, 0, res.stderr)
                argv = json.loads(log.read_text())["argv"]
                self.assertEqual(json.loads(argv[argv.index("--settings") + 1]), EXPECTED_SETTINGS)
                self.assertEqual(argv[argv.index("--model") + 1], "author-model-x")
                self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "1.00")
                self.assertEqual(argv[-1], "1.00")
                self.assertIn("--no-session-persistence", argv)
                self.assertTrue(argv[argv.index("--allowedTools") + 1].startswith("Read,Edit,Write,Grep,Glob,Agent,Bash(python3 *)"))

    def test_no_network_domain_is_allowed_in_the_sandbox(self):
        """Amendment 4: `api.anthropic.com` was only for the nested verifier; Bash gets no outbound network at all."""
        for arm in rendered_arms():
            argv = shlex.split(arm["agent_cmd"])
            settings = json.loads(argv[argv.index("--settings") + 1])
            self.assertEqual(settings["sandbox"]["network"]["allowedDomains"], [])
        self.assertNotIn("api.anthropic.com", ARMS.read_text(encoding="utf-8"))

    def test_render_leaves_the_settings_untouched(self):
        text = json.dumps(rendered_arms())
        self.assertNotIn("{{", text)
        self.assertNotIn("<fill", text)


class NestedVerifierEnvTest(unittest.TestCase):
    """runner_tee.py gives the nested verifier `claude` a fresh config dir and the quiet-network switch."""

    CODE = ("import json, os, sys; sys.stdin.read(); d = os.environ.get('CLAUDE_CONFIG_DIR'); "
            "sys.stdout.write(json.dumps({k: os.environ.get(k) for k in ('CLAUDE_CONFIG_DIR', 'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC', "
            "'CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_API_KEY')} | {'exists': os.path.isdir(d or ''), 'empty': not os.listdir(d or '.')}))")  # fmt: skip

    def run_tee(self, repo, env, code=None, exit_code=0):
        code = (code or self.CODE) + f"; sys.exit({exit_code})"
        return subprocess.run([sys.executable, str(BENCH_ROOT / "harness" / "runner_tee.py"), "--", sys.executable, "-c", code],
                              cwd=str(repo), input=b"brief", capture_output=True, check=False, env=env)

    def test_fresh_config_dir_under_tmpdir_removed_afterwards(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            tmpdir = Path(tmp) / "t"
            tmpdir.mkdir()
            outer = str(Path(tmp) / "outer-config")
            env = dict(os.environ, CLAUDE_CONFIG_DIR=outer, TMPDIR=str(tmpdir))
            res = self.run_tee(repo, env)
            seen = json.loads(res.stdout.decode())
            self.assertNotEqual(seen["CLAUDE_CONFIG_DIR"], outer)
            self.assertEqual(Path(seen["CLAUDE_CONFIG_DIR"]).parent.resolve(), tmpdir.resolve())
            self.assertTrue(seen["exists"])
            self.assertTrue(seen["empty"])
            self.assertEqual(os.listdir(tmpdir), [])  # cleaned up afterwards

    def test_config_dir_is_removed_when_the_runner_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            tmpdir = Path(tmp) / "t"
            tmpdir.mkdir()
            res = self.run_tee(repo, dict(os.environ, TMPDIR=str(tmpdir)), exit_code=3)
            self.assertEqual(res.returncode, 3)
            self.assertEqual(os.listdir(tmpdir), [])

    def test_config_dir_is_removed_when_the_command_cannot_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            tmpdir = Path(tmp) / "t"
            tmpdir.mkdir()
            res = subprocess.run([sys.executable, str(BENCH_ROOT / "harness" / "runner_tee.py"), "--", "/nonexistent/cmd"],
                                 cwd=str(repo), input=b"brief", capture_output=True, check=False, env=dict(os.environ, TMPDIR=str(tmpdir)))
            self.assertEqual(res.returncode, 127)
            self.assertEqual(os.listdir(tmpdir), [])

    def test_nonessential_traffic_off_and_credentials_pass_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            env = dict(os.environ, CLAUDE_CODE_OAUTH_TOKEN="tok-test", ANTHROPIC_API_KEY="key-test", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="0")
            seen = json.loads(self.run_tee(repo, env).stdout.decode())
            self.assertEqual(seen["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"], "1")
            self.assertEqual((seen["CLAUDE_CODE_OAUTH_TOKEN"], seen["ANTHROPIC_API_KEY"]), ("tok-test", "key-test"))

    def test_nested_env_is_pure(self):
        base = {"CLAUDE_CONFIG_DIR": "/outer", "KEEP": "1", "CLAUDE_CODE_OAUTH_TOKEN": "t"}
        env = runner_tee.nested_env(base, "/fresh")
        self.assertEqual(env, {"CLAUDE_CONFIG_DIR": "/fresh", "KEEP": "1", "CLAUDE_CODE_OAUTH_TOKEN": "t",
                               "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
        self.assertEqual(base["CLAUDE_CONFIG_DIR"], "/outer")


@unittest.skipUnless(shutil.which("bash"), "bash is required")
class SandboxProbeScriptTest(unittest.TestCase):
    def run_probe(self, tmp: Path, env_extra=None, drop=()):
        log = tmp / "claude.json"  # written by the fake claude under $TMPDIR (the probe drops every other variable)
        env = {k: v for k, v in os.environ.items() if k not in drop}
        env.update(PATH=str(fake_claude_dir(tmp)) + os.pathsep + os.environ["PATH"], TMPDIR=str(tmp), LEAK_ME="secret")
        env.update(env_extra or {})
        res = subprocess.run(["bash", str(PROBE)], cwd=str(tmp), env=env, capture_output=True, text=True, check=False)
        return res, log

    def test_syntax_and_no_local_paths(self):
        self.assertEqual(subprocess.run(["bash", "-n", str(PROBE)], check=False).returncode, 0)
        text = PROBE.read_text(encoding="utf-8")
        for needle in ("/Users/", "/home/", Path.home().name, "C:\\"):
            self.assertNotIn(needle, text)

    def test_refuses_without_a_token_and_calls_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            res, log = self.run_probe(Path(tmp), drop=("CLAUDE_CODE_OAUTH_TOKEN",))
            self.assertEqual(res.returncode, 2)
            self.assertFalse(log.exists())

    def test_the_probe_command_environment_and_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            res, log = self.run_probe(tmp, {"CLAUDE_CODE_OAUTH_TOKEN": "tok-test"}, drop=("ANTHROPIC_API_KEY",))
            self.assertEqual(res.returncode, 0, res.stderr)
            rec = json.loads(log.read_text())
            argv = rec["argv"]
            self.assertEqual(argv[:3], ["-p", "--output-format", "json"])
            self.assertEqual(argv[argv.index("--model") + 1], "claude-haiku-5-5")
            self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "0.3")
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
            self.assertEqual(argv[argv.index("--allowedTools") + 1], "Read,Edit,Write,Grep,Glob")  # no Bash pattern: tests auto-allow
            self.assertIn("--no-session-persistence", argv)
            self.assertEqual(json.loads(argv[argv.index("--settings") + 1]), EXPECTED_SETTINGS)  # identical to the arms
            # isolation like run_replay: empty HOME and config dir, only the allow-listed variables
            env = rec["env"]
            self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "tok-test")
            self.assertIsNone(env["LEAK_ME"])
            self.assertIsNone(env["ANTHROPIC_API_KEY"])
            for var in ("HOME", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "CODEX_HOME"):
                self.assertTrue(rec["dirs"][var], var)  # existed (and empty home) while the probe ran
                self.assertNotEqual(Path(env[var]).resolve(), Path.home().resolve())
            self.assertTrue(Path(rec["cwd"]).name == "repo")
            for needle in ("python3 - <<'EOF'", "python3 probe_tmp.py", "python3 probe_nested.py", "curl", "git add b.txt && git commit"):
                self.assertIn(needle, rec["stdin"])
            # items 2 and 5 are single simple commands: no `;`, `&&`, `$VAR` or `VAR=value` forms, no inline claude
            commands = [ln for ln in rec["stdin"].splitlines() if ln.startswith("python3 ")]
            self.assertEqual(commands, ["python3 - <<'EOF'", "python3 probe_tmp.py", "python3 probe_nested.py"])
            self.assertNotIn("claude -p", rec["stdin"])
            self.assertNotIn("mktemp", rec["stdin"])
            self.assertNotIn("$TMPDIR", rec["stdin"])
            self.assertNotIn("CLAUDE_CONFIG_DIR=", rec["stdin"])
            # the helpers were written into the repo before claude started
            self.assertIn("probe_tmp.py", rec["files"])
            self.assertIn("probe_nested.py", rec["files"])
            self.assertNotIn("__BENCH_DIR__", rec["files"]["probe_nested.py"])
            self.assertNotIn("__NESTED", rec["files"]["probe_nested.py"])
            self.assertIn("from harness.runner_tee import nested_env", rec["files"]["probe_nested.py"])
            self.assertIn("tmp_result.txt", rec["files"]["probe_tmp.py"])
            self.assertIn("nested_result.txt", rec["files"]["probe_nested.py"])
            self.assertIn("----- tmp_result.txt (command 2) -----", res.stdout)
            self.assertIn("----- nested_result.txt (command 5) -----", res.stdout)
            self.assertNotIn("__NESTED", rec["stdin"])
            self.assertIn("permission_denials", res.stdout)
            self.assertIn("total_cost_usd: 0.0123", res.stdout)
            self.assertNotIn("tok-test", res.stdout + res.stderr)
            self.assertEqual([p.name for p in tmp.glob("sandbox_probe.*")], [])  # temp dir removed

    def run_helpers(self, tmp: Path, env_extra=None):
        """Run the generated helper scripts for real (with a fake nested `claude` on PATH) and return their stdout and result files."""
        res, log = self.run_probe(tmp, {"CLAUDE_CODE_OAUTH_TOKEN": "tok-test"})
        files = json.loads(log.read_text())["files"]
        work = tmp / "helpers"
        work.mkdir()
        for name in ("probe_tmp.py", "probe_nested.py"):
            (work / name).write_text(files[name], encoding="utf-8")
        nested = tmp / "nested_bin"
        nested.mkdir()
        exe = nested / "claude"
        exe.write_text("#!/usr/bin/env python3\nimport json, os, sys\n"
                       "json.dump({'argv': sys.argv[1:], 'cfg': os.environ.get('CLAUDE_CONFIG_DIR'), "
                       "'nonessential': os.environ.get('CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC'), "
                       "'token': os.environ.get('CLAUDE_CODE_OAUTH_TOKEN'), 'cfg_exists': os.path.isdir(os.environ.get('CLAUDE_CONFIG_DIR', ''))}, "
                       "open(os.path.join(os.environ['TMPDIR'], 'nested.json'), 'w'))\n"
                       "print(json.dumps({'result': 'OK', 'is_error': False, 'total_cost_usd': 0.004}))\n", encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        env = dict(os.environ, PATH=str(nested) + os.pathsep + os.environ["PATH"], TMPDIR=str(tmp), CLAUDE_CODE_OAUTH_TOKEN="tok-test")
        env.update(env_extra or {})
        out = {}
        for name in ("probe_tmp.py", "probe_nested.py"):
            out[name] = subprocess.run([sys.executable, name], cwd=str(work), env=env, capture_output=True, text=True, check=False)
        return work, out

    def test_helper_scripts_mirror_the_real_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            work, out = self.run_helpers(tmp)
            self.assertEqual(out["probe_tmp.py"].returncode, 0, out["probe_tmp.py"].stderr)
            self.assertIn("tmp ok ", out["probe_tmp.py"].stdout)
            self.assertIn(f"TMPDIR={tmp}", out["probe_tmp.py"].stdout)
            self.assertEqual((work / "tmp_result.txt").read_text(), out["probe_tmp.py"].stdout)
            self.assertEqual(out["probe_nested.py"].returncode, 0, out["probe_nested.py"].stderr)
            result = (work / "nested_result.txt").read_text()
            self.assertEqual(result, out["probe_nested.py"].stdout)
            self.assertIn("env builder: harness.runner_tee.nested_env", result)  # imported, not the fallback
            for line in ("exit code: 0", "result: OK", "is_error: False", "total_cost_usd: 0.004"):
                self.assertIn(line, result)
            self.assertIn("CLAUDE_CODE_OAUTH_TOKEN: in os.environ=yes, in child env=yes", result)
            self.assertIn("ANTHROPIC_API_KEY: in os.environ=no, in child env=no", result)
            self.assertIn("'CLAUDE_CODE_OAUTH_TOKEN'", result)  # the name list
            self.assertIn("CLAUDE_CONFIG_DIR (child)=", result)
            self.assertIn(f"TMPDIR={tmp}", result)
            self.assertIn("HOME=", result)
            self.assertNotIn("tok-test", result)  # names only, never a value
            rec = json.loads((tmp / "nested.json").read_text())
            argv = rec["argv"]
            self.assertEqual(argv[:2], ["-p", "reply with OK"])
            self.assertEqual(argv[argv.index("--model") + 1], "claude-haiku-5-5")
            self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "0.05")
            self.assertEqual(argv[argv.index("--output-format") + 1], "json")
            self.assertIn("--no-session-persistence", argv)
            self.assertEqual(rec["nonessential"], "1")
            self.assertEqual(rec["token"], "tok-test")  # the inherited environment passes through, as in runner_tee.nested_env
            self.assertTrue(rec["cfg_exists"])
            self.assertFalse(Path(rec["cfg"]).exists())  # the fresh config dir is removed afterwards

    def test_probe_exit_code_follows_claude(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bin_dir = fake_claude_dir(tmp)
            (bin_dir / "claude").write_text("#!/bin/sh\ncat >/dev/null\necho 'not json'\nexit 5\n")
            env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"], TMPDIR=str(tmp), CLAUDE_CODE_OAUTH_TOKEN="t")
            res = subprocess.run(["bash", str(PROBE)], cwd=str(tmp), env=env, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 5)
            self.assertIn("could not parse", res.stdout)


if __name__ == "__main__":
    unittest.main()
