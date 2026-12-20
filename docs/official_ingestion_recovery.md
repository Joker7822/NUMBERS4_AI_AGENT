# Official Numbers4 ingestion: HTTP 403 recovery

## 発行前の確認（2026年12月21日、日本時間）

[概要の発行前チェック](https://joker7822.github.io/NUMBERS4_AI_AGENT/#issuance-checks)または `python -m numbers4_agent.cli issuance-status` で当日の状態を確認できます。外部取得や台帳への書き込みはありません。画面の判定時刻と公式結果の最終取得確認時刻は別々に表示されます。

- 日程が未承認のときは対象回と必要な直前回を空欄にします。最新回から次回を推定しません。
- 16時前でも承認済みの対象回に必要な直前回と、銀行・楽天の一致記録の有無を表示します。古い回の一致では代用できません。
- 手動の観測記録、公式取得診断、楽天の未照合履歴、二次履歴のいずれかに対象回以降の結果があれば、検証用候補の新規固定と新規発行を止めます。未照合の番号を学習・採点に使ったり、既存の発行記録を変更したりする処理はありません。
- [日次監査](https://github.com/Joker7822/NUMBERS4_AI_AGENT/actions/workflows/daily-audit.yml)は平日12時25分に起動予定です。実行の Summary で自動発行の設定、15時20分の追加取得に使う専用ランナーの設定有無、公開証拠を個別に確認できます。ランナーの稼働状況や通信許可は、この設定から判断できません。監査の成功だけでは正式な発行は確認できません。

## 復旧判定と事前予測（2026年12月19日、日本時間）

[同日03時台の取得処理](https://github.com/Joker7822/NUMBERS4_AI_AGENT/actions/runs/50356349496/job/155347364767) では、銀行のHTMLに抽せん行がなく、ブラウザーがHTTP 403を受けました。銀行0件、楽天250件、照合0件です。取得を許可された環境でのみ次の手順を使います。明示的な拒否を受けたら処理を止めます。

1. 公式資料で回号・抽せん日を人が確認します。確認後に限り、次の環境変数に回号、日付（YYYY-MM-DD）、根拠の公式URLを設定して記録します。登録時刻は日本時間で自動記録され、既存行と衝突する内容、週末、当日18時以降の新規登録は拒否されます。曜日から回号を補完しません。

   ```bash
   python -m numbers4_agent.cli register-reviewed-draw --target-round "$TARGET_ROUND" \
     --draw-date "$DRAW_DATE" --source-url "$OFFICIAL_URL" --human-reviewed
   ```

2. 通常は下記の専用ランナーで取得します。許可された端末で手動復旧する場合は、事前に最新のmainを取得し、次のコマンドで直前回を指定します。既存の照合台帳や他の回の一致だけでは成功しません。指定回が新たな取得結果の両方で一致しない場合、照合台帳・取得診断・研究キャッシュの書き込み前に停止します。

   ```bash
   python -m numbers4_agent.cli fetch-official --months-back 2 --bank-browser-fallback \
     --require-round "$((TARGET_ROUND - 1))" --save-status
   python -m numbers4_agent.cli assess-challengers
   python -m numbers4_agent.cli build-dashboard
   ```

3. 公式日程、照合台帳の追記部分、取得診断、研究キャッシュと公開データの差分を確認し、運用ブランチへ反映します。平日15時20分の追加取得は、専用ランナーが設定され、承認された当日分の直前回が欠けたときだけ実行します。手動実行時の `require_round` でも欠けた回号を指定できます。明示的なアクセス拒否が記録された場合、障害監視からの即時再試行は行いません。
4. 平日16時05分から17時50分まで15分ごとに発行状況を確認します。自動発行の許可と確認条件は[自動学習の運用手順](../AUTO_LEARNING.md)に記載しています。18時05分の確認時に、承認済みの検証用候補に証拠がない場合や、有効化した自動発行が未完了の場合はエラーになります。実際の起動は遅延することがあります。
5. GitHub上の公開証拠と抽せん後の一致が確認されるまで自動発行分は採点対象になりません。二次履歴の事後的な正式化は行いません。

[同日14時38分の取得ログ](https://github.com/Joker7822/NUMBERS4_AI_AGENT/actions/runs/50449703652/job/155665138560)でも銀行側のHTTP 403が記録されました。銀行0件、楽天250件、照合0件です。実際の復旧には公開元が許可した取得経路での一致確認が必要です。

## Confirmed incident

On GitHub-hosted `ubuntu-latest`, the Mizuho Numbers4 monthly HTML template
contains no usable draw rows. Chromium also receives HTTP 403 from the bank
host. Rakuten still publishes rows, but these **must not** be labeled
independently verified without matching bank observations.

The verification gate intentionally remains fail-closed: no bank source means
zero verified official rows, regardless of historical secondary mirror counts.
The nightly workflow now exits nonzero if zero bank/Rakuten matches are obtained,
after writing source diagnostics and an incident.

## Restore an authorized bank source

1. Verify that automated requests are permitted for the bank publisher and
   obtain an authorized access route (or a publisher-supported structured feed).
   Do not bypass access controls or scrape through an unapproved third-party
   mirror.
2. If an authorized machine can access the **original bank URL** and its
   explicit round/date/four-digit results, register it as a repo-scoped GitHub
   Actions runner. Keep it patched, isolated from untrusted pull requests and
   limited to this repository.
3. Assign a dedicated runner label such as `numbers4-official`; in GitHub
   **Settings → Secrets and variables → Actions → Variables**, set the repository
   variable `NUMBERS4_OFFICIAL_RUNNER` to that exact label.
   Without the variable the workflow uses `ubuntu-latest`.
4. Manually run **Numbers4 Official-Primary Results and Historical Evidence**
   from GitHub Actions, or inspect the next scheduled run.
5. Inspect the `numbers4-official-source-diagnostics` artifact. A successful
   data recovery requires `bank_rows > 0`,
   `publisher_matched_rows > 0`, and records in
   `data/auto_verified_draws.jsonl` only for exactly agreeing bank and
   independently published Rakuten rows. The run should not be considered
   recovered just because the workflow job started or the dashboard deployed.
6. If HTTP 403 persists on the authorized runner, request sanctioned
   machine-readable access from the publisher. No code-only workaround is
   demonstrated as safe or functional.

## Safety invariants

- Source URLs must remain approved HTTPS publisher domains.
- Both publications must independently supply matching round, draw date and
  four-digit winning number. A shared third-party mirror cannot replace bank
  evidence.
- A browser page or a successful HTTP response without explicit matching
  results must not increment verified draws.
- Preserve immutable forecast and observation ledgers.
- Never infer predictive skill from retrospective results or authorize purchases.

## 2026-11-26 follow-up

The public Mizuho Numbers4 results page still exposes a table template without
explicit draw rows in the retrieved HTML:
https://www.mizuhobank.co.jp/takarakuji/check/numbers/numbers4/index.html

The bank's historical index is public, but its current-year template alone does
not establish a working structured feed:
https://www.mizuhobank.co.jp/takarakuji/check/numbers/backnumber/index.html

A successful PR workflow is a code validation result, not live data recovery.
The dedicated authorized runner is restricted to non-PR main-branch jobs;
PR validation runs on a GitHub-hosted runner with read-only token permissions.
A malformed publisher/month response is rejected atomically.

No publisher permission, access to a configured authorized runner, or fresh
dual-source matches were established by this code change. Do not populate the
approved schedule from generic weekday rules or promote secondary observations.

## 2026-11-26 access-denial handling

The main-branch run https://github.com/Joker7822/NUMBERS4_AI_AGENT/actions/runs/45748239749
reported 0 bank rows, 255 Rakuten rows and 0 matched rows. The bank raw HTML
contained no usable result rows; browser requests returned HTTP 403 for all
12 requested months (2025-12 through 2026-11).

Explicit HTTP 401, 403 or 429, or a detected browser access-block page, now
halts requests to that publisher for the remainder of the sync. The browser
fallback is for ordinary empty templates, not for retrying explicit denial.
The other publisher remains independent and its unverified observations remain
research-only. Diagnostics distinguish denied requests from months not requested.
This reduces unnecessary requests, but is not a restoration of bank access.
A publisher-authorized route and actual dual-source matches remain required.

## PR validation concurrency

The read-only official-source PR validation queue is isolated per PR number.
A newer commit may cancel validation of the same PR; it cannot cancel a main
branch ingestion through this concurrency group. Production keeps the existing
numbers4-official-feed-main lock and does not cancel running jobs. This removes
queue contention between PR validation and production; it does not speed up
publisher network requests or restore publisher access. Existing queued runs
created with the former workflow may remain in the old queue.
