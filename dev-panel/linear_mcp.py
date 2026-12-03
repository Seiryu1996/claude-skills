#!/usr/bin/env python3
"""Claude Code の Linear MCP で取った issue を、パネルが読む写しにする（API キー不要）。

Claude が mcp__linear__list_issues を呼んだ結果は会話の記録（~/.claude/projects/*/<セッション>.jsonl）に残る。
この道具はその記録から、一番新しい list_issues の呼び出しと同じ条件（cursor 以外）の結果をすべて拾い、
id で重ねて ~/.claude/strategy/dev-panel/linear_mcp/<フォルダ>.json に書く。中身を打ち直さないのでトークンを使わない。

使い方: python3 linear_mcp.py <リポジトリのフォルダ> [--scope "表示する名前"] [--progress 0.42]
"""
import glob, json, os, re, sys

args = sys.argv[1:]
if not args:
    sys.exit(__doc__)
root = os.path.abspath(os.path.expanduser(args[0]))
opt = {args[i]: args[i + 1] for i in range(1, len(args) - 1) if args[i].startswith("--")}
cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
files = sorted(glob.glob(os.path.join(cfg, "projects", "*", "*.jsonl")), key=os.path.getmtime, reverse=True)[:5]

calls, results = [], {}
for f in files:
    for line in open(f, errors="ignore"):
        if "mcp__linear__list_issues" not in line and '"tool_result"' not in line:
            continue
        try:
            j = json.loads(line)
        except Exception:
            continue
        for b in (j.get("message") or {}).get("content") or []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "mcp__linear__list_issues":
                calls.append((j.get("timestamp", ""), b["id"], b.get("input") or {}))
            elif b.get("type") == "tool_result":
                c = b.get("content")
                t = "".join(x.get("text", "") for x in c if isinstance(x, dict)) if isinstance(c, list) else str(c or "")
                results[b.get("tool_use_id")] = t
    if calls:
        break
if not calls:
    sys.exit("list_issues の呼び出しが記録に見つからない（先に Claude が MCP で取る）")
calls.sort()
want = {k: v for k, v in calls[-1][2].items() if k != "cursor"}
issues = {}
for _, cid, inp in calls:
    if {k: v for k, v in inp.items() if k != "cursor"} != want or cid not in results:
        continue
    try:
        for x in json.loads(results[cid]).get("issues", []):
            issues[x["id"]] = x
    except Exception:
        pass
if not issues:
    sys.exit("結果が読めない")
scope = opt.get("--scope") or " / ".join(str(want[k]) for k in ("team", "project", "assignee") if want.get(k)) or "自分の担当"
d = os.path.expanduser("~/.claude/strategy/dev-panel/linear_mcp")
os.makedirs(d, exist_ok=True)
out = os.path.join(d, re.sub(r"[^A-Za-z0-9_.-]", "_", root.strip("/")) + ".json")
keep = ("id", "title", "statusType", "status", "labels", "completedAt", "canceledAt", "description")
json.dump({"scope": scope, "progress": float(opt["--progress"]) if "--progress" in opt else None, "filter": want,
           "issues": [{k: x[k] for k in keep if k in x} for x in issues.values()]}, open(out, "w"), ensure_ascii=False)
print(f"写した: {len(issues)} 件 → {out}")
