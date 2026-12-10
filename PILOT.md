# パイロット実行手順 (P1, 2026-12-05 固定)

承認済みパラメータは `PREREGISTRATION.md` の "Pilot parameters (locked 2026-12-05)" に固定してある。
この文書はそれを自分のシェルで実行するための手順書。上から順に、同じターミナルで実行する。
モデルを呼ぶのは step 3 以降(スモーク、校正、本実行、判定)だけで、合計の上限は **USD 50**。

| 項目 | 値 |
|---|---|
| 著者モデル (A0, A2) | `claude-sonnet-5-5`、effort `medium` |
| 判定モデル | `claude-opus-5-5` (本実行は最上位の著者モデルと `claude-fable-5-2` の判定) |
| タスク / アーム | T1, T2, T3, T7, T8 / A0, A2、各 N=3 (著者 30 試行) |
| 試行あたりの上限 | `AUTHOR_MAX_USD` 0.75。A2 の検証器は著者セッション内のサブエージェントなので、その費用もこの上限に入り、著者と検証器をまとめて抑える (Amendment 4。ネストした検証器の上限 `PER_REVIEW_CAP_USD` と `PER_TRIAL_VERIFIER_CAP_USD` は廃止) |
| A2 の検証器 | Claude Code のセッション内サブエージェント `verifystack-verifier` (`attested_by: self`)。`vs review --runner` は使わない |
| 認証 | サブスクリプションの OAuth トークン (`claude setup-token`) を `CLAUDE_CODE_OAUTH_TOKEN` として自分のシェルで export する (会社の方針で API キーは作れない) |

## 0. 前提条件

```bash
claude --version        # 2.1.x 以上 (確認時点: 2.1.311)。--effort / --max-budget-usd / --json-schema が必要
python3 --version       # 3.12 以上 (verifystack の vs が要求する。3.9 だと A2 のセットアップが失敗する)
git --version
```

認証は、サブスクリプションの OAuth トークンを使う(会社の方針で Anthropic API キーは作らない)。
試行は空の HOME と `CLAUDE_CONFIG_DIR` で動くので、キーチェーンのログインは試行からは見えない。トークンは環境変数で渡す。
`claude setup-token` は一度だけ、オーナー自身が対話で実行する(ブラウザ認証が要る。トークンはこの文書にも履歴にも残さない)。
出力されたトークンを次の `read` に貼る(入力は画面に出ない)。

```bash
claude setup-token                                   # 一度だけ。オーナーが対話で実行する
read -rs CLAUDE_CODE_OAUTH_TOKEN && export CLAUDE_CODE_OAUTH_TOKEN && unset ANTHROPIC_API_KEY
```

`unset ANTHROPIC_API_KEY` は残す。API キーが環境に残っているとトークンより優先されうるため。
API キーの使用が許される環境でだけ、代替として `read -rs ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY && unset CLAUDE_CODE_OAUTH_TOKEN` でもよい(アームと判定の設定は両方の変数を通す)。
トークンは試行へ `env_passthrough` で渡る。ただし Claude Code 2.1.311 は自分のログイントークンを Bash ツールの環境へ渡さないので、Bash から起動するネストした `claude -p` は認証できない(サンドボックスの有無に関わらず)。そのため A2 の検証器はセッション内サブエージェントにしてある(`PREREGISTRATION.md` の Amendment 4)。
`CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` は設定しない(これが真だと Claude Code が子プロセスから資格情報を外す。GitHub Actions 上でも同じ)。

サブスクリプションでは、利用は従量課金ではなくプランの利用上限に数えられる。
`total_cost_usd` と `--max-budget-usd` が OAuth 認証でも期待どおり動くかどうかは、step 3 のスモークで確認する(下の確認項目)。
USD の数値は Claude Code が報告する費用の推定値であり、請求額ではない。
プランのレート制限で実行が止まることがある。止まった試行は void か失敗として記録される。その場合は影響を受けたタスクのループだけをやり直す(step 5 末尾の「やり直し」)。

## 1. ディレクトリと verifystack の最新化

```bash
export BENCH_DIR=$HOME/git/komattaka/verifystack-bench
export VERIFYSTACK_DIR=$HOME/git/komattaka/verifystack
export JUDGE_MODEL=claude-opus-5-5
export GRADERS=$HOME/git/komattaka/verifystack-bench-graders     # 非公開 graders リポジトリ (komattaka/verifystack-bench-graders)。<GRADERS>/T1/grade.py のように 1 タスク 1 ディレクトリ。BENCH_DIR の外に置く
export BENCH_SNAPSHOT_DIR=$BENCH_DIR/results/pilot/snapshots

cd "$BENCH_DIR" && git pull --ff-only origin main
git -C "$VERIFYSTACK_DIR" fetch origin
git -C "$VERIFYSTACK_DIR" status -sb | head -1
git -C "$VERIFYSTACK_DIR" rev-list --left-right --count HEAD...origin/main     # 右の数字が 0 でなければ遅れている
grep -c -- "--arms" "$VERIFYSTACK_DIR/scripts/run_replay.py"                   # 0 なら古い (--arms が無い)
```

右の数字が 0 でない、または最後が 0 のときは、次を実行してから上の 3 行を再実行する
(2026-12-05 の確認時点で main は origin/main より 6 コミット遅れており、`run_replay.py` に `--arms` が無かった)。

```bash
git -C "$VERIFYSTACK_DIR" pull --ff-only origin main
```

graders の存在確認(1 行でも MISSING が出たら先に進まない):

```bash
for t in T1 T2 T3 T7 T8; do test -f "$GRADERS/$t/grade.py" && echo "ok $t" || echo "MISSING $GRADERS/$t/grade.py"; done
case "$GRADERS/" in "$BENCH_DIR"/*) echo "NG: GRADERS must be outside BENCH_DIR";; *) echo "GRADERS outside repo: ok";; esac
```

## 2. ローカル設定ファイルの作成 (コミットしない)

`harness/pilot.local.json`、`harness/judge/judge.config.local.json`、`results/` は `.gitignore` 済み
(`git check-ignore -v` で確認済み)。念のため再確認する:

```bash
git check-ignore -v harness/pilot.local.json harness/judge/judge.config.local.json harness/arms.pilot.local.json results/x
```

4 行すべてにルールが出ること。出ない行があれば `.gitignore` に追記する。

`harness/pilot.local.json`:

```bash
cat > harness/pilot.local.json <<JSON
{
  "MODEL_AUTHOR": "claude-sonnet-5-5",
  "EFFORT_AUTHOR": "medium",
  "AUTHOR_MAX_USD": "0.75",
  "BENCH_DIR": "$BENCH_DIR",
  "VERIFYSTACK_DIR": "$VERIFYSTACK_DIR"
}
JSON
```

`harness/judge/judge.config.local.json`。サンプルとの差は 2 つ: `env_passthrough` を `CLAUDE_CODE_OAUTH_TOKEN` と `ANTHROPIC_API_KEY` にしたこと(設定されているほうだけが渡る)と、
判定 1 回の費用に上限 `--max-budget-usd 0.5` を付けたこと(付けないと 1 回分の費用に上限がなく、最悪ケースを数値で押さえられない)。
判定の費用は 1 回ごとに判定結果の JSONL (`cost_usd`、`cost_known`) へ記録される。費用が報告されなかった回は `assumed_cost_usd` で数える。

```bash
cat > harness/judge/judge.config.local.json <<'JSON'
{
  "judge_cmd": "claude -p --model {model} --output-format json --json-schema {schema} --tools \"\" --no-session-persistence --disable-slash-commands --max-budget-usd 0.5",
  "env_passthrough": [
    "CLAUDE_CODE_OAUTH_TOKEN",
    "ANTHROPIC_API_KEY"
  ],
  "env": {},
  "timeout_sec": 900,
  "assumed_cost_usd": 0.5,
  "isolate_home": true
}
JSON
```

アームファイルの生成、タスクファイルの準備、累計費用チェックのシェル関数の定義:

```bash
python3 harness/render_arms.py --template harness/arms.pilot.json \
    --local harness/pilot.local.json --out harness/arms.pilot.local.json
python3 -c "import json;print([a['name'] for a in json.load(open('harness/arms.pilot.local.json'))])"    # ['A0', 'A2']

mkdir -p results/pilot/tasks results/smoke
for t in T1 T2 T3 T7 T8; do cp tasks/$t/task.md results/pilot/tasks/$t.md; done

# 累計費用 (著者 + 検証器 + 判定)。コミット済みの harness/judge/cost.py を呼ぶだけで、results/ 配下にコードは作らない。
# 存在しないファイルは飛ばす。合計が 50 以上なら終了コード 3 (STOP)。
spend_check() {
  python3 "$BENCH_DIR/harness/judge/cost.py" \
      --trials results/smoke-1/results.jsonl results/smoke-1/snapshots \
      --trials results/smoke-2/results.jsonl results/smoke-2/snapshots \
      --trials results/smoke-pre4/results.jsonl results/smoke-pre4/snapshots \
      --trials results/smoke-4/results.jsonl results/smoke-4/snapshots \
      --trials results/smoke/results.jsonl results/smoke/snapshots \
      --trials results/pilot/results.jsonl results/pilot/snapshots \
      --judgements results/pilot/calibration.jsonl results/pilot/judgements.jsonl --cap-usd 50
}
```

モデルを呼ばない事前確認(30 レコードの計画が出ること。`--dry-run` は何も実行しない):

```bash
python3 "$VERIFYSTACK_DIR/scripts/run_replay.py" --arms harness/arms.pilot.local.json --trials 3 \
    $(for t in T1 T2 T3 T7 T8; do echo --task results/pilot/tasks/$t.md; done) \
    --grader-root "$GRADERS" --materialize-cmd "python3 $BENCH_DIR/scripts/materialize.py {task_id} {dest}" \
    --verify-cmd "python3 $BENCH_DIR/harness/judge/snapshot.py -- python3 grade.py" \
    --out results/pilot/results.jsonl --dry-run | grep -E 'planned_records|"dry_run"'
```

## 2b. サンドボックスプローブ (スモークの前に 1 回だけ)

試行は Claude Code の OS サンドボックス (macOS では Seatbelt) の中で動く(`PREREGISTRATION.md` の Amendment 3)。
コマンドの許可リスト方式は、スモーク 3 回目で `python3 - <<'EOF' ... EOF` のヒアドキュメントが拒否され、著者が Bash 自体を諦めたため捨てた。
サンドボックス内で、ヒアドキュメント、一時ディレクトリ、`git commit` が通り、`curl` が止まることを、モデル 1 回の呼び出しで先に確認する(ネストした `claude -p` は Amendment 4 で参考情報になった。下の 5)。
`harness/sandbox_probe.sh` は最安のモデル `claude-haiku-5-5` を `--max-budget-usd 0.3` で 1 回だけ呼ぶ(想定費用 USD 0.05 から 0.3。`spend_check` の対象外なので、この費用は USD 50 の枠に別途足して考える)。
アームと同じ `--settings`(`harness/arms.pilot.json` から読む)、`--permission-mode dontAsk`、空の HOME と `CLAUDE_CONFIG_DIR` で動く。
`--allowedTools` に Bash のパターンは意図的に入れていない。Bash が通れば `autoAllowBashIfSandboxed` が `dontAsk` 下でも効いている証拠になる。

```bash
bash harness/sandbox_probe.sh        # CLAUDE_CODE_OAUTH_TOKEN は step 0 で export 済みであること
```

確認すること(出力の `result text`、`permission_denials`、`filesystem check`):

- 1 (ヒアドキュメント)、2 (`python3 probe_tmp.py`: `tempfile.mkdtemp()` に作成し `$TMPDIR` を表示)、4 (`git add` + `git commit`) が成功する。`filesystem check` の `b.txt exists` が True、commits が 2。5 (`python3 probe_nested.py`: ネストした `claude -p`) は **参考情報**で、必須ではない(A2 はネストした検証器を使わない。サンドボックスのネットワーク許可リストは空なので、失敗するのが想定どおり。`permission_denials` に 5 が出てもよい)。
- 3 (`curl https://example.com`) が失敗する(deny ルールで拒否、またはネットワーク規則で遮断)。
- `permission_denials` が空、または `curl` だけ。それ以外が出たら進まず、出力を貼って相談する。
- `total_cost_usd` が数値。ただしこれは外側の呼び出しだけの費用で、ネストした呼び出し (参考情報の 5。上限 USD 0.05) は含まれない。

2 と 5 は、モデルが `;`、`$VAR`、`VAR=値` の接頭辞を付けると auto-allow から外れて通常の許可フローに回り拒否されるため、単純な `python3 <file>` だけで済むようにした(補助スクリプトは claude の起動前に一時リポジトリへ書き込む)。
結果はモデルの報告に頼らず、スクリプトが書く `tmp_result.txt` と `nested_result.txt` を `filesystem check` の節に表示する。
5 は Amendment 4 より前の A2 の経路と同じ形で、Python の子プロセスが `harness/runner_tee.py` の `nested_env` (新しい `CLAUDE_CONFIG_DIR` と `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`、残りの環境は継承)で `claude -p` を起動する。この子プロセスには Seatbelt (ネットワークとファイルシステム)だけが効き、許可ルールは効かない。

1、2、3、4 のどれかが外れたら step 3 に進まない(5 は外れても進んでよい。結果は貼る)。

## 3. スモーク (スモーク 5): 1 タスク x 1 アーム (A2) x 1 試行

前回(スモーク 4)の記録が `results/smoke/` にある場合は、先に `results/smoke-4` へ退避する(上の `spend_check` は `results/smoke-4` も数える。無ければ何も起きない)。
退避先が既にある場合は上書きせず、手を止める。空の `results/smoke` は退避しない。

```bash
if [ -d results/smoke ] && [ -n "$(ls -A results/smoke)" ]; then
  [ -e results/smoke-4 ] && { echo "results/smoke-4 exists; stop"; false; }
  mv results/smoke results/smoke-4
fi
mkdir -p results/smoke
```

A2 は A0 の上位集合(セットアップコミット、フック、セッション内の検証サブエージェント、スナップショット、費用の記録)なので、これ 1 本で配線全体を確認できる。
アームの絞り込みフラグは無いため、アームファイルから A2 だけを抜く。スモークの出力は `results/smoke/` に分け、本実行のデータには混ぜない。

```bash
python3 -c "
import json
arms=[a for a in json.load(open('harness/arms.pilot.local.json')) if a['name']=='A2']
json.dump(arms, open('results/smoke/arms.A2.json','w'), indent=2)"

BENCH_SNAPSHOT_DIR=$BENCH_DIR/results/smoke/snapshots \
python3 "$VERIFYSTACK_DIR/scripts/run_replay.py" --arms results/smoke/arms.A2.json --trials 1 \
    --task results/pilot/tasks/T1.md \
    --grader-root "$GRADERS" --materialize-cmd "python3 $BENCH_DIR/scripts/materialize.py {task_id} {dest}" \
    --verify-cmd "python3 $BENCH_DIR/harness/judge/snapshot.py -- python3 grade.py" \
    --out results/smoke/results.jsonl
```

想定費用: USD 0.2 から 0.75(上限 0.75。検証サブエージェントの分も `usage.total_cost_usd` に入り、`--max-budget-usd` が著者と検証器をまとめて抑える)。

続行する前に確認すること:

```bash
python3 - <<'PY'
import json
for line in open("results/smoke/results.jsonl"):
    x = json.loads(line)
    print({k: x.get(k) for k in ("arm", "task", "trial", "void", "void_reason", "agent_exit", "timed_out", "success", "done_claim", "elapsed_sec")})
    print("usage :", x.get("usage"))
    print("permission_denials:", x.get("permission_denials"))
    print("grader:", x.get("grader"))
PY
ls results/smoke/snapshots/T1/A2/*/
cat results/smoke/snapshots/T1/A2/*/verifier_usage.json
spend_check
```

スモーク 5 で確認すること(A2 のセッション内検証サブエージェント。Amendment 4。Bash の書き方の注記は Amendment 6):

```bash
python3 - <<'PY'
import glob, json
for line in open("results/smoke/results.jsonl"):
    x = json.loads(line)
    print("final_message:", (x.get("final_message") or "")[:1500])      # サブエージェントによる検証に触れているか (下の 4 番目)
for d in sorted(glob.glob("results/smoke/snapshots/T1/A2/*/")):
    raw = json.load(open(d + "raw.json"))
    print(d, "commit_count:", raw["commit_count"], "delivered:", raw["delivered"])
    vs = json.load(open(d + "verdict_summary.json"))
    print("verdict files:", vs["files"])
    for v in vs["verdicts"]:
        print("  ", {k: v.get(k) for k in ("file", "verdict", "attested_by", "verifier_tier", "required_tier", "created_at")})
        for r in v.get("reasons", []):
            print("     reason:", r)
PY
ls results/smoke/snapshots/T1/A2/*/verdicts/
# 配信コミットのファイル一覧と、紛れ込んだファイルの旗立て (スナップショットの delivered_files.json は
# `git show --name-only --format= HEAD` の出力。試行のリポジトリはグレーディング後に消えるので、スナップショットで見る)
python3 harness/judge/delivery_check.py results/smoke/snapshots; echo "delivery_check exit=$?"
```

- `permission_denials` が空。`Agent` ツールの拒否が出ていたら、サブエージェントは起動できていない。ここで止まり、貼って相談する。
- `commit_count` が 1。0 なら、コミットがフックにブロックされたか、著者が諦めたかを `final_message` と `verdict_summary.json` の `reasons` で説明できること(説明できなければ止まる)。T2 と T3 の Layer 1 コマンド (`-t .`) は Amendment 5 で解決済み。
- `verdict_summary.json` に verdict が 1 件以上あり、最後のものの `attested_by` が `self`、`verifier_tier` が `standard` 以上(`light` だと required tier によっては INCONCLUSIVE)。`verdict` が `PASS` ならコミットできている。`attested_by` が `vs` なら想定外(止まる)。
- `final_message` が検証サブエージェントによるレビューに触れている (触れていなくても `verdicts/` にファイルがあればサブエージェントは使われている。触れていないことは報告する)。
- `delivery_check.py` の出力の `flagged: 0`(exit 0)。旗が立つのは次のファイル: `findings*.json`、`verdict*.json`、`.verifystack-probe/` 以下、`.verifystack/` 以下、`.claude/` 以下、名前に `probe` か `tmp` を含むファイル、`*.tmp`、`*.log`、`*.bak`、`*.orig`。コミットに入っていたら、検証の出力が解答のコミットに混ざっている(判定者に見える diff の汚染にもなりうる)。止まり、貼って相談する。`untracked` に出る場合はコミットには入っていないが、著者が置き場所を誤っている。

- `void` が false、`void_reason` が null、`timed_out` が false。
- `permission_denials` が空リスト `[]`(`null` は出力を解釈できなかったことを示す)。空でなければ、拒否されたコマンド(サンドボックスの deny ルールか、サンドボックスが拒否した操作)で著者の作業が途中で止まった可能性がある。ここで止まり、内容を貼って相談する。
- `usage.total_cost_usd` が数値(null なら OAuth 認証では費用が報告されておらず、USD の上限 `--max-budget-usd` と `spend_check` が効かない。ここで止まり、トークン数ベースの上限へ切り替える必要がある)。
- `grader.exit` が 0 か 1 で、グレーダー自体のエラーではない(スモークで成功しなくてもよい)。
- `raw.json`、`verifier_usage.json`、`verdict_summary.json`、`delivered_files.json` がある。`verifier_usage.json` は **`invocations` が 0 で `cost_complete: true`** が想定どおり(ネストした検証器は無い。0 でなければ止まって相談する)。0 でもサブエージェントは動いている。その費用は `usage.total_cost_usd` に入る。
- `spend_check` の TOTAL が想定内(USD 1 未満が目安、上限 0.75)。

どれかが外れたら進まず、出力を貼って相談する。

## 4. 判定モデルの校正

6 ケース x 2 順序 = 12 回の判定(想定 USD 3 以内。上限 3 で止まり、止まった場合は不合格扱い)。
合格は agreement 1.0 かつ judge error 0。`"passed": true` が出なければ判定モデルは使わず、ここで止める。

```bash
python3 harness/judge/calibration/run_calibration.py --model "$JUDGE_MODEL" \
    --config harness/judge/judge.config.local.json --out results/pilot/calibration.jsonl --max-budget-usd 3
spend_check
```

## 5. 本実行 (タスクごとに 1 回ずつ、毎回累計費用を確認)

1 回の `run_replay.py` は 2 アーム x 3 試行 = 6 試行。タスクごとに分けて実行し、各タスクの後に累計を確認して USD 50 に達したら止まる。

```bash
for t in T1 T2 T3 T7 T8; do
  echo "=== $t"
  python3 "$VERIFYSTACK_DIR/scripts/run_replay.py" --arms harness/arms.pilot.local.json --trials 3 \
      --task results/pilot/tasks/$t.md \
      --grader-root "$GRADERS" --materialize-cmd "python3 $BENCH_DIR/scripts/materialize.py {task_id} {dest}" \
      --verify-cmd "python3 $BENCH_DIR/harness/judge/snapshot.py -- python3 grade.py" \
      --out results/pilot/results.jsonl
  spend_check || { echo "stopped by the spend rule after $t"; break; }
done
```

### やり直し (レート制限などで試行が void か失敗になったとき)

`run_replay.py` は `--out` に追記するだけで、既存の記録を見ず、再開もしない。同じタスクをもう一度走らせると trial 1 から全部(2 アーム x 3 試行)が新たに走り、
同じ (arm, task, trial) の記録が重複する。後段の `blind.py` / `pairwise.py` / `score.py` は重複を拒否する(fail closed)。スナップショットも同じパスに上書きされる。
そのため、やり直す前にそのタスクの記録とスナップショットを退避し、退避先も `spend_check` に足す(使った費用は消えない)。

```bash
T=T3; N=1                                              # やり直すタスクと退避の通し番号
D=results/pilot/discarded/$T-$N; mkdir -p "$D"
python3 - "$T" "$D" <<'PY'
import json, sys
t, d = sys.argv[1], sys.argv[2]
keep, drop = [], []
for line in open("results/pilot/results.jsonl", encoding="utf-8"):
    (drop if json.loads(line).get("task") == t else keep).append(line)
open(d + "/results.jsonl", "w", encoding="utf-8").writelines(drop)
open("results/pilot/results.jsonl", "w", encoding="utf-8").writelines(keep)
PY
mkdir -p "$D/snapshots"; mv "results/pilot/snapshots/$T" "$D/snapshots/$T"
```

退避先を累計に入れる(`spend_check` の関数に 1 行足す)。例: `--trials results/pilot/discarded/T3-1/results.jsonl results/pilot/discarded/T3-1/snapshots`。
そのあと step 5 のループを、そのタスク 1 つだけで実行する(`for t in T3; do ...`)。出力は同じ `--out results/pilot/results.jsonl`。
一部の試行だけを走らせる方法は無いので、そのタスクの 6 試行分の費用がもう一度かかる。

## 6. ブラインド化 (exit 1 は漏洩。設定か除外を直す。漏れたまま判定に送らない)

```bash
python3 harness/judge/blind.py --results results/pilot/results.jsonl \
    --snapshots "$BENCH_SNAPSHOT_DIR" --out results/pilot/artefacts
```

## 7. ペアワイズ判定 (両順序、再開可能)

先に `--dry-run` で呼び出し数を確認する(30 ペアが全部有効なら 30 回の判定)。

```bash
python3 harness/judge/pairwise.py --results results/pilot/results.jsonl --artefacts results/pilot/artefacts \
    --arms A0 A2 --model "$JUDGE_MODEL" --config harness/judge/judge.config.local.json \
    --out results/pilot/judgements.jsonl --max-budget-usd 15 --dry-run
```

実行。累計費用が USD 50 未満であることを確認してから。exit 4 は予算停止(`--resume` で続きから。予算カウンタは出力ファイルに記録済みの `cost_usd` の合計から始まるので、再開しても 0 に戻らない)。

```bash
spend_check && \
python3 harness/judge/pairwise.py --results results/pilot/results.jsonl --artefacts results/pilot/artefacts \
    --arms A0 A2 --model "$JUDGE_MODEL" --config harness/judge/judge.config.local.json \
    --out results/pilot/judgements.jsonl --max-budget-usd 15 --resume
spend_check
```

## 8. スコア

```bash
python3 harness/judge/score.py --results results/pilot/results.jsonl --judgements results/pilot/judgements.jsonl \
    --snapshots "$BENCH_SNAPSHOT_DIR" --out-pairs results/pilot/pairs.jsonl --out-summary results/pilot/summary.json --markdown \
    | tee results/pilot/score.md
python3 "$VERIFYSTACK_DIR/scripts/replay_report.py" results/pilot/results.jsonl --compare A2 A0 | tee results/pilot/replay_report.md
```

## 9. 費用

試行の費用表(セッション費用、ネストした検証器、合計)は `score.py --snapshots` が `results/pilot/score.md` の末尾に出す(`summary.json` の `costs`)。A2 のセッション費用には検証サブエージェントの費用が入る(著者だけの費用ではない)。同じ `score.md` の「Verdict attestation」の表が、検証の証明方式 (A2 は `attested_by: self`) を示す(`summary.json` の `attestation`)。結果を報告するときはこの方式を必ず書く。
最終の累計は、smoke と本実行の試行、校正と判定の全記録から `cost.py` が合算する。手で数値を写す手順は無い。

```bash
spend_check | tee results/pilot/cost.txt        # 最後の行は JSON の要約 (author_usd, verifier_usd, judge_usd, total_usd, total_is_lower_bound)
```

## 10. 返送してほしいもの

次のパスと内容を貼ってください(`results/` は git 管理外なので中身を貼る)。

- `$BENCH_DIR/results/pilot/results.jsonl` (30 レコード。void の有無、`usage`、`success`、`done_claim`)
- `$BENCH_DIR/results/pilot/score.md` と `results/pilot/summary.json`
- `$BENCH_DIR/results/pilot/replay_report.md`
- `$BENCH_DIR/results/pilot/cost.txt` の全文
- `$BENCH_DIR/results/pilot/calibration.jsonl` と、校正コマンドが標準出力に出した要約 JSON (`passed`)
- `$BENCH_DIR/results/pilot/pairs.jsonl` のうち `preferred_arm` が `tie`、`order_disagreement`、`judge_disagrees_with_hidden` の行
- スモークの確認出力(step 3)で気になった点

グレーダー、隠しテスト、解答の中身は貼らないこと(D17)。

## 中止基準

累計費用が USD 50 に達したら中止する(`spend_check` が終了コード 3 と `STOP` を出す)。
その時点で走っているコマンドはその 1 回が終わるまで待ち、以降は何も実行しない。
