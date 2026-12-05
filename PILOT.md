# パイロット実行手順 (P1, 2026-12-05 固定)

承認済みパラメータは `PREREGISTRATION.md` の "Pilot parameters (locked 2026-12-05)" に固定してある。
この文書はそれを自分のシェルで実行するための手順書。上から順に、同じターミナルで実行する。
モデルを呼ぶのは step 3 以降(スモーク、校正、本実行、判定)だけで、合計の上限は **USD 50**。

| 項目 | 値 |
|---|---|
| 著者モデル (A0, A2) | `claude-sonnet-5-5`、effort `medium` |
| 判定モデル | `claude-opus-5-5` (本実行は最上位の著者モデルと `claude-fable-5-2` の判定) |
| タスク / アーム | T1, T2, T3, T7, T8 / A0, A2、各 N=3 (著者 30 試行) |
| 試行あたりの上限 | `AUTHOR_MAX_USD` 0.75、`PER_REVIEW_CAP_USD` 0.5 |
| 認証 | `ANTHROPIC_API_KEY` を自分のシェルで export するだけ |

## 0. 前提条件

```bash
claude --version        # 2.1.x 以上 (確認時点: 2.1.311)。--effort / --max-budget-usd / --json-schema が必要
python3 --version       # 3.9 以上 (標準ライブラリのみ。確認時点: 3.9.6)
git --version
```

API キーは自分で入力する(この文書にも履歴にも残さないなら `read -rs ANTHROPIC_API_KEY` でも可)。
サブスクリプション用トークンが残っていると API 予算ではなくそちらが使われうるので外す。

```bash
export ANTHROPIC_API_KEY=...        # ここは自分で入力する
unset CLAUDE_CODE_OAUTH_TOKEN
```

## 1. ディレクトリと verifystack の最新化

```bash
export BENCH_DIR=/Users/takaaki.komazaki/git/komattaka/verifystack-bench
export VERIFYSTACK_DIR=/Users/takaaki.komazaki/git/komattaka/verifystack
export JUDGE_MODEL=claude-opus-5-5
export GRADERS=/abs/path/to/private/graders     # 非公開 graders リポジトリ。<GRADERS>/T1/grade.py のように 1 タスク 1 ディレクトリ。BENCH_DIR の外に置く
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
cat > harness/pilot.local.json <<'JSON'
{
  "MODEL_AUTHOR": "claude-sonnet-5-5",
  "EFFORT_AUTHOR": "medium",
  "AUTHOR_MAX_USD": "0.75",
  "PER_REVIEW_CAP_USD": "0.5",
  "BENCH_DIR": "/Users/takaaki.komazaki/git/komattaka/verifystack-bench",
  "VERIFYSTACK_DIR": "/Users/takaaki.komazaki/git/komattaka/verifystack"
}
JSON
```

`harness/judge/judge.config.local.json`。サンプルとの差は 2 つ: `env_passthrough` を `ANTHROPIC_API_KEY` のみにしたことと、
判定 1 回の費用に上限 `--max-budget-usd 0.5` を付けたこと(付けないと 1 回分の費用に上限がなく、最悪ケースを数値で押さえられない)。

```bash
cat > harness/judge/judge.config.local.json <<'JSON'
{
  "judge_cmd": "claude -p --model {model} --output-format json --json-schema {schema} --tools \"\" --no-session-persistence --disable-slash-commands --max-budget-usd 0.5",
  "env_passthrough": [
    "ANTHROPIC_API_KEY"
  ],
  "env": {},
  "timeout_sec": 900,
  "assumed_cost_usd": 0.5,
  "isolate_home": true
}
JSON
```

アームファイルの生成、タスクファイルの準備、累計費用チェッカー(`results/` 配下なのでコミットされない)の作成:

```bash
python3 harness/render_arms.py --template harness/arms.pilot.json \
    --local harness/pilot.local.json --out harness/arms.pilot.local.json
python3 -c "import json;print([a['name'] for a in json.load(open('harness/arms.pilot.local.json'))])"    # ['A0', 'A2']

mkdir -p results/pilot/tasks results/pilot/judge-spend results/smoke
for t in T1 T2 T3 T7 T8; do cp tasks/$t/task.md results/pilot/tasks/$t.md; done

cat > results/spend_check.py <<'PY'
import glob, json, sys
from pathlib import Path
sys.path.insert(0, ".")
from harness.judge import cost

LIMIT = 50.0
total, lower = 0.0, False
for name in ("smoke", "pilot"):
    res = Path(f"results/{name}/results.jsonl")
    if not res.is_file():
        continue
    rows = [json.loads(line) for line in res.read_text().splitlines() if line.strip()]
    for a in cost.cost_summary(rows, Path(f"results/{name}/snapshots")):
        print(f"{name:6} {a['arm']:3} trials={a['trials']:2} author={a['author_usd']:.4f} verifier={a['verifier_usd']:.4f} "
              f"verifier_runs={a['verifier_invocations']} unknown(author/verifier)={a['author_unknown_trials']}/{a['verifier_unknown_trials']}")
        total += a["total_usd"]
        lower = lower or a["total_is_lower_bound"]
judge = 0.0
for f in sorted(glob.glob("results/pilot/judge-spend/*.json")):
    judge += float(json.loads(Path(f).read_text()).get("spent_usd") or 0.0)
print(f"judge (calibration + pairwise) = {judge:.4f}")
grand = total + judge
print(f"CUMULATIVE {'>= ' if lower else ''}{grand:.4f} USD of {LIMIT:.0f}")
if grand >= LIMIT:
    print("STOP: cumulative spend reached the limit. Do not run anything else.")
    sys.exit(3)
PY
```

モデルを呼ばない事前確認(30 レコードの計画が出ること。`--dry-run` は何も実行しない):

```bash
python3 "$VERIFYSTACK_DIR/scripts/run_replay.py" --arms harness/arms.pilot.local.json --trials 3 \
    $(for t in T1 T2 T3 T7 T8; do echo --task results/pilot/tasks/$t.md; done) \
    --grader-root "$GRADERS" --materialize-cmd "python3 $BENCH_DIR/scripts/materialize.py {task_id} {dest}" \
    --verify-cmd "python3 $BENCH_DIR/harness/judge/snapshot.py -- python3 grade.py" \
    --out results/pilot/results.jsonl --dry-run | grep -E 'planned_records|"dry_run"'
```

## 3. スモーク: 1 タスク x 1 アーム (A2) x 1 試行

A2 は A0 の上位集合(セットアップコミット、フック、ネストした検証器、スナップショット、費用の記録)なので、これ 1 本で配線全体を確認できる。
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

想定費用: 著者 USD 0.2 から 0.75(上限 0.75)に、検証器 1 回あたり最大 0.5。多くは合計 USD 1 前後、最大でも検証器 2 回で約 1.75(見込みで、実測前の推定)。

続行する前に確認すること:

```bash
python3 - <<'PY'
import json
for line in open("results/smoke/results.jsonl"):
    x = json.loads(line)
    print({k: x.get(k) for k in ("arm", "task", "trial", "void", "void_reason", "agent_exit", "timed_out", "success", "done_claim", "elapsed_sec")})
    print("usage :", x.get("usage"))
    print("grader:", x.get("grader"))
PY
ls results/smoke/snapshots/T1/A2/*/
cat results/smoke/snapshots/T1/A2/*/verifier_usage.json
python3 results/spend_check.py
```

- `void` が false、`void_reason` が null、`timed_out` が false。
- `usage.total_cost_usd` が数値(null なら著者費用が取れていない。ここで止まる)。
- `grader.exit` が 0 か 1 で、グレーダー自体のエラーではない(スモークで成功しなくてもよい)。
- `raw.json` と `verifier_usage.json` がある。`verifier_usage.json` は `cost_complete: true`。`invocations` が 0 なら著者が検証器を使っていない(許容。ただしその旨を後で報告する)。
- `spend_check.py` の CUMULATIVE が想定内(USD 2 未満)。

どれかが外れたら進まず、出力を貼って相談する。

## 4. 判定モデルの校正

6 ケース x 2 順序 = 12 回の判定(想定 USD 3 以内。上限 3 で止まり、止まった場合は不合格扱い)。
合格は agreement 1.0 かつ judge error 0。`"passed": true` が出なければ判定モデルは使わず、ここで止める。

```bash
python3 harness/judge/calibration/run_calibration.py --model "$JUDGE_MODEL" \
    --config harness/judge/judge.config.local.json --out results/pilot/calibration.jsonl --max-budget-usd 3 \
    | tee results/pilot/judge-spend/calibration-$(date +%s).json
python3 results/spend_check.py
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
  python3 results/spend_check.py || { echo "stopped by the spend rule after $t"; break; }
done
```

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

実行。累計費用が USD 50 未満であることを確認してから。exit 4 は予算停止(`--resume` で続きから。ただし再開のたびに予算カウンタが 0 から始まるので、都度 `spend_check.py` を見る)。

```bash
python3 results/spend_check.py && \
python3 harness/judge/pairwise.py --results results/pilot/results.jsonl --artefacts results/pilot/artefacts \
    --arms A0 A2 --model "$JUDGE_MODEL" --config harness/judge/judge.config.local.json \
    --out results/pilot/judgements.jsonl --max-budget-usd 15 --resume \
    | tee results/pilot/judge-spend/pairwise-$(date +%s).json
```

## 8. スコア

```bash
python3 harness/judge/score.py --results results/pilot/results.jsonl --judgements results/pilot/judgements.jsonl \
    --snapshots "$BENCH_SNAPSHOT_DIR" --out-pairs results/pilot/pairs.jsonl --out-summary results/pilot/summary.json --markdown \
    | tee results/pilot/score.md
python3 "$VERIFYSTACK_DIR/scripts/replay_report.py" results/pilot/results.jsonl --compare A2 A0 | tee results/pilot/replay_report.md
```

## 9. 費用

`harness/judge/cost.py` は関数のみでコマンドラインが無い。試行の費用表(著者、検証器、合計)は `score.py --snapshots` が
`results/pilot/score.md` の末尾に出す(`summary.json` の `costs`)。判定の費用は判定結果の JSONL に残らないため、
ステップ 4 と 7 で保存した出力の `spent_usd` から合算する。最終の累計は次で出る。

```bash
python3 results/spend_check.py | tee results/pilot/cost.txt
```

## 10. 返送してほしいもの

次のパスと内容を貼ってください(`results/` は git 管理外なので中身を貼る)。

- `$BENCH_DIR/results/pilot/results.jsonl` (30 レコード。void の有無、`usage`、`success`、`done_claim`)
- `$BENCH_DIR/results/pilot/score.md` と `results/pilot/summary.json`
- `$BENCH_DIR/results/pilot/replay_report.md`
- `$BENCH_DIR/results/pilot/cost.txt` の全文
- `$BENCH_DIR/results/pilot/judge-spend/*.json` (校正の `passed` と `spent_usd`、ペアワイズの `spent_usd`)
- `$BENCH_DIR/results/pilot/pairs.jsonl` のうち `preferred_arm` が `tie`、`order_disagreement`、`judge_disagrees_with_hidden` の行
- スモークの確認出力(step 3)で気になった点

グレーダー、隠しテスト、解答の中身は貼らないこと(D17)。

## 中止基準

累計費用が USD 50 に達したら中止する(`results/spend_check.py` が終了コード 3 と `STOP` を出す)。
その時点で走っているコマンドはその 1 回が終わるまで待ち、以降は何も実行しない。
