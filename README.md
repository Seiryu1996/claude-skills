# claude-skills

[Claude Code](https://claude.com/claude-code) で使うスキルの置き場です。各スキルのフォルダの `README.md` に導入手順があります。

| スキル | 中身 | 導入手順 |
| --- | --- | --- |
| [dev-panel](dev-panel/) | 開発の進み具合を見るパネルと、動いている Claude を 1 人 1 キャラで見せるバーチャルオフィス | [dev-panel/README.md](dev-panel/README.md) |

## 共通の入れ方
スキルは `~/.claude/skills/<スキル名>/` に置くと Claude Code が読み込みます。

```sh
git clone https://github.com/Seiryu1996/claude-skills.git
mkdir -p ~/.claude/skills
cp -R claude-skills/<スキル名> ~/.claude/skills/
```
入れたら Claude Code を開き直してください。更新は `git pull` してからもう一度コピーします。
