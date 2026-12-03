---
name: dev-panel
description: |
  開発の進み具合を Orca の端末を右に分割して出し続けるパネル（どのプロジェクトでも使う。git・gh がなくても出せる所だけ出す）。全体の %・済む見込み・今日のコミット、「いま進めている物」（一言・workflow の段 ✓/▶/○・PR の CI）、注意（止まった作業・CI 失敗・衝突）、動いている Claude のモデルと effort（サブエージェントごと）、この先の順番、最近の済、確認待ち。2 秒ごとに描き直す。
  TRIGGER: 「進捗」「進み具合」「パネル」「いまどこまで」と言われた時は open で起動する。長い作業を始める時・区切りごとに say で「いま」を書き換える。
---

# 開発パネル

```sh
P=~/.claude/skills/dev-panel/panel.py
python3 $P open <リポジトリのフォルダ>          # 今の端末を右に分割して起動（既定）
python3 $P open <フォルダ> --tab                # 別のタブで起動
python3 $P say <フォルダ> "#65 猫を小さく → #64 練習"   # 「いま」の行を書き換える
python3 $P <フォルダ> --once                     # 1 回だけ出す（確かめ用）
python3 $P office <フォルダ> [--port=8790] [--no-open]  # バーチャルオフィス（1 エージェント = 1 キャラ）を Orca のブラウザで右に開く
```

- 持ち主が「進捗」と言ったら、文で答える前に `open` でパネルを出す（もう出ていれば出し直さない。`orca terminal list --json` の title／preview で見る）。
- **エージェントの務め**: 作業を始める時・workflow を回す時・PR を出す/マージする時に `say` で「いま」を 1 行に書く。何もしていない時は `say <フォルダ> ""` で空にする。
- % の数え方: 計画の issue（ラベル `計画`）の本文の `#番号` を並びとし、閉じた = 1、作業中 = workflow の段の割合（走っている段は半分）、ブランチ名 `feature/65-64-…` の issue は最低 5%、ほか = 0。
- workflow は Claude の記録（`$CLAUDE_CONFIG_DIR/projects/*/*/subagents/workflows/wf_*/journal.jsonl` と台本の `meta.phases`）から読み、台本にこのフォルダのパスが書いてある物だけを出す。workflow の `description` に `#番号` を書くと、その issue の % に入る。
- 読むだけ（gh は 60 秒ごと）。「いま」の一言は `~/.claude/strategy/dev-panel/<フォルダのパス>.json`。
- モデルと effort は Claude の会話の記録（`$CLAUDE_CONFIG_DIR/projects/*/*.jsonl` の最後の `model`・`effort`）から読む。30 分以内に書いたセッションのうち、このフォルダで動く物・このフォルダを触る workflow を持つ物を出す（`--all` で全部）。● は 90 秒以内に動いた。
- 済む見込みは直近 7 日に閉じた issue の数で割る。注意の欄は 30 分動かない workflow・10 分書かないサブエージェント・CI 失敗・衝突の PR。
- ラベル名が違うプロジェクトは `PANEL_PLAN_LABELS`・`PANEL_WAIT_LABELS`（`|` 区切り）で替える。計画の issue がなければ全 issue で数える。
- panel.py を書き換えると、開いているパネルは次の描き直しで自分を読み直す。

## アカウント・プラン・使用状況
- 読む所: 各設定の置き場（`~/.claude`・`$CLAUDE_CONFIG_DIR`・Orca の `claude-profiles/*/home`）の `.claude.json` の `oauthAccount`（プラン・枠の段）と `cachedUsageUtilization`（週の全体・週の Fable の % と戻る時刻・追加利用）。同じアカウントは 1 行にまとめる。**メールは出さない**。
- 使用率は**ライブ**: ステータス行が数秒ごとに受ける `rate_limits` を `statusline-tee.sh` が `~/.claude/strategy/dev-panel/live/<置き場の sha1 先頭 12>.json` に写し、元のステータス行（`<置き場>/dev-panel-statusline.orig`）へそのまま渡す。入れるのは `python3 $P live`（各置き場の `settings.json` の `statusLine` を替える）。パネルは 60 秒ごとに設定を見て、Orca などに戻されていたら自分で入れ直し注意に出す。ライブにない枠（週の Fable など）は `.claude.json` の `cachedUsageUtilization` の値を「N 時間前の値」と添えて残す。ライブの写しがなければ前の通り（6 時間より古いと「古い値」、戻る時刻を過ぎた値は「—」）。
- 今日の使用量: 会話の記録（`projects/**/*.jsonl`・サブエージェント込み）の `usage` をモデルごとに足す。advisor の Fable は `iterations` の `advisor_message` から数える。≈$ は `additionalModelCostsCache` の値段で直した目安（定額プランの請求ではない）。記録は追記分だけ読む。

## GitHub と Linear の切り替え
- 進みの欄の上に `[ GitHub 40.8% ]  Linear 52.0%` と **出どころごとの進捗率を別々に** 出す。枠で囲んだ方が今の表示で、その下の一覧（この先・済・確認待ち）もその出どころの issue になる。
- **切り替えのキー**（パネルを出し続けている間・右の分割の画面にフォーカスして押す）:
  - `g` … GitHub
  - `l` … Linear
  - `Tab` … 交互に切り替え
  - 選んだ方はフォルダごとに覚え、次に開いても同じ方で出る。
- 起動の時に決める: `panel.py <フォルダ> --source=linear`（`--once` でも効く）。
- Linear のつなぎ方は 2 つ。**楽なのは MCP**（Google でログインした Linear を Claude Code の MCP でつないでいる時）:
  - 持ち主は Claude に「**Linear をパネルにつないで**」と言うだけ。URL（`https://linear.app/<組織>/...`）も API キーも要らない。
  - API キーがある時はそちらを先に使う（60 秒ごとに自分で取る）。キーは環境変数 `LINEAR_API_KEY` か `~/.config/dev-panel/linear_key`（1 行）。画面にもエラーにも出さない。
  - どちらもなければ「Linear: 未接続（Claude に…と言うだけ）」と出て GitHub だけ。
- MCP の写しは **Claude が取った時点の写し**（パネルは MCP を呼べない別のプロセスなので）。表示に「MCP・11/28 00:51 の写し」と時刻を出す。パネルを更新する時・issue を動かした後に Claude が取り直す。

### Claude がする手順（「Linear をパネルにつないで」と言われたら）
1. `mcp__linear__whoami` でつながっているかを見る（名前・メールは画面にも報告にも出さない）。
2. 範囲を決める: ブランチ名・コミットの `ABC-123` があれば `get_issue` でそのプロジェクトとチームを取る。なければ自分の担当（`assignee: "me"`）。
3. `mcp__linear__list_issues` を **同じ条件で** 呼ぶ: `assignee`/`team`/`project` と `updatedAt: "-P30D"`、`limit: 100`、`fields: ["id","title","statusType","status","labels","completedAt"]`。`hasNextPage` が真なら `cursor` だけ変えて続きも呼ぶ。
4. `python3 ~/.claude/skills/dev-panel/linear_mcp.py <リポジトリのフォルダ> --scope "表示の名前"`。会話の記録から一番新しい list_issues と同じ条件（cursor 以外）の結果を全部拾って写しに書く（結果を打ち直さないのでトークンを使わない）。写しは `~/.claude/strategy/dev-panel/linear_mcp/<フォルダ>.json`。
5. `panel.py <フォルダ> --once --source=linear` で出ることを確かめ、持ち主には「Linear の進捗 N%・何件済」を日本語で短く報告する。
- 範囲: `--linear-team=ENG` / `--linear-project=名前` > `~/.config/dev-panel/linear.json`（`{"<フォルダの絶対パス>": {"team": "ENG", "project": "名前"}}`）> リポジトリの `.dev-panel.json`（`{"linear": {"team": "ENG"}}`）> ブランチ名・最近のコミットの `ENG-12` から推す > 自分の担当。
- Linear の数え方: 完了・取り消しは済、「進行中」（started）は半分まで数える。計画のラベルの issue の本文に書いた `ENG-12` の並びがあればそれ、なければ全 issue。プロジェクトを指定した時は Linear 自身の進み（%）も添える。

## goal と ultracode
- モデルの欄のセッションごとに `ultracode ON/OFF` と `goal 設定中 / 達成 / なし`・条件の文・まだの理由（Claude Code の判定の文のまま）を出す。
- 読むのはセッションの記録に Claude Code が付ける印だけ（`ultra_effort_enter` / `ultra_effort_exit`・`goal_status`）。会話の中に「ultracode is off」と書いてあっても数えない。印が 1 つもなければ OFF。

## バーチャルオフィス（office.py・office.html）
- `panel.py office` が 127.0.0.1:8790 で小さな配りを立て、`/state.json`（2.5 秒ごとに作り直す）と `office.html` を出す。読むだけ。Ctrl+C で止める。
- 島 = セッション（親の席・王冠の印・サブエージェント）と workflow（札・段の進みの棒・完了／止まったのはんこ）。キャラ = 1 エージェント。服の色はモデル（opus 紫・sonnet 青・haiku 緑・fable 金）、髪と肌は名前のハッシュ。
- 様子: 90 秒以内に書いた = 打鍵・モニターが光る、10 分以内 = きょろきょろ、それより前 = Zzz、記録の末尾に使用量の上限の文 = 🍙 上限で休み。吹き出しは最後の道具（Bash → コマンド中・Read → 読んでる …）。触れると モデル・effort・最後の道具と一言。
- 右上の［オフィス］［元の表示］で切り替える（V か Tab キーでも。選んだ方を覚える）。元の表示は `/panel.txt?cols=<桁>` で `render()` をそのまま色つきで出し、幅はページに合わせる（50〜110 桁）。
- ［🎭 キャラ］の板: 見た目（ドット／3D。どちらも同じ箱の組み合わせから描く。3D は回して面に陰）・親のキャラ・ほかの人（おまかせ＝名前のハッシュ）。キャラをクリックするとその人だけ次のキャラへ（名前で覚える）。設定はブラウザの localStorage `officeChars`。キャラは全部オリジナル（社員・ヨル・ピリ・モチ・ボルト・シノ・おばけ・ペン・ケロ。`office.html` の `CHARS` と `build()`）。実在のゲームのキャラは作らない。`/?gallery` で全キャラの見本。持ち主の画像は `chars/` に PNG・GIF・WebP を置くと 🖼 で並ぶ（中身は持ち主が用意する。エージェントは他社のキャラを描かない・探して入れない）。
- 新しく来たキャラは扉から歩いて席に着き、消えたキャラは扉へ帰る。会話（誰が誰に話したか）は記録にないので描かない。

## 動き・音・話しかけ（オフィス）
- 仕草: 来た人は手を振る・待ちの人はときどきコーヒーメーカー（右下）へ行く・作業中は伸び・寝ている人は上下にゆれる・workflow が終わると跳ねて 🎉。
- 話す: 3 秒ごとの様子を前と比べ、来た・手が空いた・上限・再開・帰った・workflow の始まり／段の済み／終わり／止まった・「いま」の行が替わった を、キャラの吹き出しと右下の話の欄で知らせる。40 秒に 1 回、動いている人が今していることをつぶやく。
- キャラをクリック = その人の今の様子を話す。右クリック（Shift+クリック）= 着替え。上の 📣 = 親が全体の状況（人数・workflow の %・いま）を話す。
- 🔇／🔊 = 効果音（WebAudio で作る。素材なし）・🤐／🗣 = 日本語の読み上げ（ブラウザの speechSynthesis）。どちらも初めは切ってあり、localStorage `officeSound` に覚える。テスト中は入れない。
- 画像キャラの出どころは cpanel の下と `chars/CREDITS.md`（Gopher CC BY 4.0・Ferris CC0・Tux 表示で可・Duke BSD）。

