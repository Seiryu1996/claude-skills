# 開発パネル（dev-panel）導入手順

Claude Code の作業の進み具合を見るパネルです。
- 端末に出す表示（全体の %・いまの作業・注意）
- ブラウザで見るバーチャルオフィス（動いている Claude 1 人 = 1 キャラ）

## 要るもの
- macOS か Linux と、Python 3（追加の部品は要りません）
- Claude Code
- あると便利: `gh`（GitHub の issue・PR を出す）、Orca（右に分割して自動で開く）

## 入れ方（1 分）
```sh
git clone https://github.com/Seiryu1996/claude-skills.git
mkdir -p ~/.claude/skills
cp -R claude-skills/dev-panel ~/.claude/skills/
```
そのあと Claude Code を開き直す（スキル `dev-panel` が読み込まれます）。

更新する時は `cd claude-skills && git pull` のあと、もう一度 `cp -R dev-panel ~/.claude/skills/`。

## 使い方
Claude Code で「進捗を出して」と言えば、Claude が開きます。自分で開く時は次の通りです。

```sh
P=~/.claude/skills/dev-panel/panel.py
python3 $P <リポジトリのフォルダ>                     # 端末にパネルを出す
python3 $P office <リポジトリのフォルダ> --no-open    # バーチャルオフィスを起動
```
オフィスはブラウザで http://127.0.0.1:8790/ を開きます。

### 使用率をライブにする（任意）
```sh
python3 ~/.claude/skills/dev-panel/panel.py live
```
Claude Code のステータス行が数秒ごとに受ける使用率（5 時間・週）をパネルへ写します。各設定の置き場の `settings.json` の `statusLine` を `statusline-tee.sh` 経由に替え、元のコマンドは `dev-panel-statusline.orig` に控えて今まで通り動かします。戻す時は `settings.json` の `statusLine.command` をその控えの中身に戻します。入れないと、Claude Code が時々取った値（数時間前のことがある）を出します。

## オフィスの操作
| 操作 | すること |
| --- | --- |
| 上の［元の表示］／ V キー | 端末と同じ文字の表示に切り替え |
| 🎭 キャラ | ドット／3D、親とほかの人のキャラを選ぶ |
| キャラをクリック | その人が今の様子を話す |
| キャラを右クリック | その人だけ着替え |
| 📣 | 全体の状況を話す |
| 🔇 / 🤐 | 効果音／読み上げのオン・オフ（初めは切ってあります） |

自分の画像キャラは `~/.claude/skills/dev-panel/chars/` に PNG を置くと選べます（背景は透明がおすすめ）。

## 注意
- 読むだけの道具です。手元の Claude の記録を読み、外へは送りません（gh を使う時だけ GitHub に問い合わせます）。
- 同梱のキャラ画像の出どころとライセンスは `chars/CREDITS.md`（Gopher は CC BY 4.0 なので作者の表示を残してください）。
- 止める: 端末で Ctrl+C。
