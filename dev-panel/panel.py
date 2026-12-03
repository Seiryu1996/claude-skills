#!/usr/bin/env python3
"""開発パネル: どのプロジェクトでも、進み具合を % で、今の作業・動いている Claude のモデルと effort を出し続ける。

  panel.py open [フォルダ] [--tab]      Orca の今の端末を右に分割して起動（--tab は別タブ。Orca の外なら今の端末で動く）
  panel.py [フォルダ]                    出し続ける（2 秒ごと。GitHub は 60 秒ごと）
  panel.py [フォルダ] --once             1 回だけ出す
  panel.py [フォルダ] --all              このフォルダに関係ない Claude のセッションも出す
  panel.py say [フォルダ] "今の一言"     「いま」の行を書く（空文字で消す）
  panel.py office [フォルダ] [--port=8790] [--no-open]  バーチャルオフィス（1 エージェント = 1 キャラ）を Orca のブラウザで開く
  --source=github|linear                  issue の出どころ（出し続けている間は g / l / Tab キーで切り替え・覚える）
  --linear-team=ENG --linear-project=名前  Linear の範囲（省くと設定ファイル・ブランチ名の ENG-12 から推す）

Linear は API キー（環境変数 LINEAR_API_KEY か ~/.config/dev-panel/linear_key）があれば使う。キーは画面に出さない。

フォルダを省くと今のフォルダ。git でなくても・gh がなくても動く（出せる所だけ出す）。
計画のラベルは 計画|plan|roadmap|epic、確認待ちは ユーザー確認待ち|needs-decision|question|blocked（環境変数 PANEL_PLAN_LABELS・PANEL_WAIT_LABELS で替える）。
"""
import glob, json, os, re, select, shutil, subprocess, sys, time, unicodedata, urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.expanduser("~/.claude/strategy/dev-panel")
CFG = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
PLAN_LABELS = set((os.environ.get("PANEL_PLAN_LABELS") or "計画|plan|roadmap|epic").split("|"))
WAIT_LABELS = set((os.environ.get("PANEL_WAIT_LABELS") or "ユーザー確認待ち|needs-decision|question|blocked").split("|"))
EFFORTS = "low|medium|high|xhigh|max"

ARGS = sys.argv[1:]
CMD = ARGS[0] if ARGS and ARGS[0] in ("open", "say", "office", "live") else "watch"
if CMD != "watch":
    ARGS = ARGS[1:]
FLAGS = {a for a in ARGS if a.startswith("--")}
POS = [a for a in ARGS if not a.startswith("--")]
if POS and os.path.isdir(os.path.expanduser(POS[0])):
    ROOT, REST = os.path.abspath(os.path.expanduser(POS[0])), POS[1:]
else:
    ROOT, REST = os.getcwd(), POS
COLOR = "--no-color" not in FLAGS
OPT = {a.split("=", 1)[0]: a.split("=", 1)[1] for a in FLAGS if "=" in a}
LIN_ID = r"\b([A-Z][A-Z0-9]{1,9}-\d+)\b"


def c(code, s):
    return f"\033[{code}m{s}\033[0m" if COLOR else s


def sh(*cmd):
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def plain(s):
    return re.sub(r"\033\[[0-9;]*m", "", s)


def wid(s):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in plain(s))


def cut(s, n):
    s = " ".join(str(s).split()) if "\n" in str(s) else s  # 改行は枠を崩すので 1 行に
    if wid(s) <= n:
        return s
    out, k = "", 0
    for ch in plain(s):
        d = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if k + d > n - 1:
            return out + "…"
        out, k = out + ch, k + d
    return out


def bar(p, n):
    k = int(round(n * max(0.0, min(1.0, p))))
    return c("32", "█" * k) + c("90", "░" * (n - k))


def ago(t):
    s = int(time.time() - t)
    return f"{s} 秒前" if s < 60 else f"{s // 60} 分前" if s < 3600 else f"{s // 3600} 時間前"


def short_model(m):
    return (m or "?").replace("claude-", "")


def state_file():
    os.makedirs(STATE, exist_ok=True)
    return os.path.join(STATE, re.sub(r"[^A-Za-z0-9_.-]", "_", ROOT.strip("/")) + ".json")


# ---- open / say ----------------------------------------------------------------
if CMD == "open":
    run = f"python3 '{os.path.join(HERE, 'panel.py')}' '{ROOT}'"
    orca = os.environ.get("ORCA_CLI_COMMAND") or "/Applications/Orca.app/Contents/Resources/bin/orca"
    if not os.path.exists(orca) and not shutil.which(orca):
        print(f"Orca の CLI がない。この端末で動かす: {run}")
        os.execvp("python3", ["python3", os.path.join(HERE, "panel.py"), ROOT])
    if "--tab" in FLAGS or not os.environ.get("ORCA_TERMINAL_HANDLE"):
        out = sh(orca, "terminal", "create", "--worktree", f"path:{ROOT}", "--title", "開発パネル", "--command", run, "--keep-open", "--json") \
            or sh(orca, "terminal", "create", "--title", "開発パネル", "--command", run, "--keep-open", "--json")
    else:
        out = sh(orca, "terminal", "split", "--terminal", os.environ["ORCA_TERMINAL_HANDLE"],
                 "--direction", "horizontal", "--command", run, "--keep-open", "--json")
    print(out or "起動できなかった")
    sys.exit(0)

if CMD == "say":
    json.dump({"text": " ".join(REST), "at": datetime.now().strftime("%H:%M")}, open(state_file(), "w"), ensure_ascii=False)
    print("ok")
    sys.exit(0)

def live_install(quiet=False):
    """各設定の置き場のステータス行を statusline-tee.sh 経由にする（元は dev-panel-statusline.orig に控える）。替えた数を返す。"""
    tee = 'sh "$HOME/.claude/skills/dev-panel/statusline-tee.sh"'
    n = 0
    for d in [os.path.expanduser("~/.claude")] + glob.glob(os.path.expanduser("~/Library/Application Support/orca/claude-profiles/*/home")):
        f = os.path.join(d, "settings.json")
        try:
            j = json.load(open(f))
        except Exception:
            continue
        cmd = (j.get("statusLine") or {}).get("command", "")
        if "statusline-tee" in cmd:
            continue
        if cmd:
            open(os.path.join(d, "dev-panel-statusline.orig"), "w").write(cmd)
        j["statusLine"] = {"type": "command", "command": tee}
        tmp = f + ".tmp"
        json.dump(j, open(tmp, "w"), ensure_ascii=False, indent=2)
        os.replace(tmp, f)
        n += 1
        if not quiet:
            print("替えた:", d)
    return n


LIVE_CHK = {"t": 0, "fixed": 0}

if CMD == "live":
    print(f"ステータス行の写しを入れた（{live_install()} か所。済みの所はそのまま）")
    sys.exit(0)


# ---- Claude の記録を読む ---------------------------------------------------------
def tail(path, n=300_000):
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - n))
            return f.read().decode("utf-8", "ignore")
    except OSError:
        return ""


def last(pat, text):
    m = re.findall(pat, text)
    return m[-1] if m else ""


def model_effort(text):
    return last(r'"model":"(claude-[^"]+)"', text), last(rf'"effort":"({EFFORTS})"', text)


def default_effort():
    """設定の既定（effortLevel と model）。書いていなければ空。"""
    for p in (os.path.join(CFG, "settings.json"), os.path.expanduser("~/.claude/settings.json")):
        try:
            d = json.load(open(p))
            e = " / ".join(x for x in (d.get("model"), d.get("effortLevel")) if x)
            if e:
                return e
        except Exception:
            pass
    return ""


def workflow_runs(sess_dir, related_only):
    out = []
    for jp in glob.glob(os.path.join(sess_dir, "subagents", "workflows", "wf_*", "journal.jsonl")):
        if os.path.getmtime(jp) < time.time() - 12 * 3600:
            continue
        run = os.path.basename(os.path.dirname(jp))
        scripts = glob.glob(os.path.join(sess_dir, "workflows", "scripts", f"*-{run}.js"))
        src = open(scripts[0], encoding="utf-8", errors="ignore").read() if scripts else ""
        if related_only and ROOT not in src:
            continue
        head = src.split("}\n", 1)[0]
        desc = (re.search(r"description:\s*['\"`]([^'\"`]*)", head) or [None, run])[1]
        phases = re.findall(r"title:\s*['\"`]([^'\"`]*)", head)
        started, done = {}, set()
        for ln in open(jp, encoding="utf-8", errors="ignore"):
            try:
                e = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if e.get("type") == "started":
                started[e["key"]] = (e.get("phase") or e.get("label") or "?", e.get("label") or "", e.get("agentId"))
            elif e.get("type") == "result":
                done.add(e["key"])
        ph_done = {v[0] for k, v in started.items() if k in done}
        running = [v for k, v in started.items() if k not in done]
        ph_run = {v[0] for v in running}
        if not phases:
            phases = list(dict.fromkeys(v[0] for v in started.values()))
        finished = bool(phases) and all(p in ph_done for p in phases) and not running
        if not running and not finished and time.time() - os.path.getmtime(jp) > 1800:
            finished = None  # 止まった
        total = max(1, len(phases))
        frac = 1.0 if finished else (sum(1 for p in phases if p in ph_done and p not in ph_run) + 0.5 * len(ph_run)) / total
        agents = []
        for ph, label, aid in running:
            ap = os.path.join(os.path.dirname(jp), f"agent-{aid}.jsonl")
            m, e = model_effort(tail(ap, 120_000))
            agents.append({"phase": ph, "label": label, "model": m, "effort": e, "path": ap,
                           "t": os.path.getmtime(ap) if os.path.exists(ap) else 0})
        out.append({"desc": desc, "phases": phases, "done": ph_done, "run": ph_run, "frac": frac, "finished": finished,
                    "mtime": os.path.getmtime(jp), "agents": agents, "issues": [f"#{n}" for n in re.findall(r"#(\d+)", desc)] + re.findall(LIN_ID, desc)})
    out.sort(key=lambda w: w["mtime"], reverse=True)
    return out


FLAGSCAN = {}  # jsonl → {"off": 読んだ所, "goal": 最後の goal, "ultra": (on/off, 時刻)}


def session_flags(jp):
    """goal（/goal の条件と達成か）と ultracode の入り切りを、ファイルを少しずつ読んで覚える。"""
    st = FLAGSCAN.setdefault(jp, {"off": 0, "goal": None, "ultra": None})
    try:
        size = os.path.getsize(jp)
        if size < st["off"]:
            st.update(off=0, goal=None, ultra=None)
        with open(jp, "rb") as f:
            f.seek(st["off"])
            data = f.read()
    except OSError:
        return st
    end = data.rfind(b"\n") + 1
    st["off"] += end
    for raw in data[:end].splitlines():
        if b"goal_status" not in raw and b"ultra_effort" not in raw:
            continue
        txt = raw.decode(errors="ignore")
        ts = last(r'"timestamp":"([^"]+)"', txt)
        if '"attachment":{"type":"goal_status"' in txt:
            try:
                a = json.loads(txt).get("attachment") or {}
                g = {"cond": a.get("condition", ""), "met": a.get("met"), "t": ts}
                if a.get("reason"):
                    g["reason"] = a["reason"]
                elif st["goal"] and st["goal"]["cond"] == g["cond"]:
                    g["reason"] = st["goal"].get("reason", "")
                st["goal"] = g
            except Exception:
                pass
        if txt.startswith('{"') and '"type":"attachment"' in txt[:400]:  # Claude Code が付けた印だけ（会話の中の文字は見ない）
            m = re.search(r'"attachment":\{"type":"ultra_effort_(enter|exit)"', txt)
            if m:
                st["ultra"] = (m.group(1) == "enter", ts)
    return st


def sessions():
    """動いている Claude のセッション（30 分以内に書いた物）。このフォルダに関係する物だけ（--all で全部）。"""
    out = []
    for jp in glob.glob(os.path.join(CFG, "projects", "*", "*.jsonl")):
        mt = os.path.getmtime(jp)
        if mt < time.time() - 1800:
            continue
        text = tail(jp)
        cwd = last(r'"cwd":"([^"]+)"', text)
        sess_dir = jp[:-6]
        related = cwd == ROOT or cwd.startswith(ROOT + "/") or ROOT in text
        wfs = workflow_runs(sess_dir, related_only=not related)
        if not related and not wfs and "--all" not in FLAGS:
            continue
        m, e = model_effort(text)
        subs = []
        for ap in glob.glob(os.path.join(sess_dir, "subagents", "agent-*.jsonl")):
            if time.time() - os.path.getmtime(ap) < 120:
                sm, se = model_effort(tail(ap, 120_000))
                meta = {}
                try:
                    meta = json.load(open(ap[:-6] + ".meta.json"))
                except Exception:
                    pass
                subs.append({"label": meta.get("description") or os.path.basename(ap)[6:14], "model": sm, "effort": se, "path": ap,
                             "t": os.path.getmtime(ap)})
        fl = session_flags(jp)
        out.append({"id": os.path.basename(jp)[:8], "path": jp, "cwd": cwd, "model": m, "effort": e, "t": mt, "wfs": wfs, "subs": subs,
                    "goal": fl["goal"], "ultra": fl["ultra"]})
    out.sort(key=lambda s: s["t"], reverse=True)
    return out


# ---- アカウント・プラン・使用状況 ---------------------------------------------------
def config_dirs():
    """Claude の設定の置き場（既定の ~/.claude・Orca のプロフィール・今の CLAUDE_CONFIG_DIR）。"""
    out = []
    for d in [os.path.expanduser("~/.claude"), CFG] + sorted(glob.glob(os.path.expanduser(
            "~/Library/Application Support/orca/claude-profiles/*/home"))):
        d = os.path.abspath(d)
        if d not in out and os.path.isdir(d):
            out.append(d)
    return out


LIVE_NAMES = {"five_hour": "5 時間", "seven_day": "週の全体", "seven_day_opus": "週の Opus", "seven_day_sonnet": "週の Sonnet",
              "seven_day_fable": "週の Fable"}


def live_limits(d):
    """statusline-tee.sh が写したステータス行の rate_limits。(取った時刻, [limit…]) か None。"""
    import hashlib
    key = hashlib.sha1(os.path.abspath(d).encode()).hexdigest()[:12]
    f = os.path.join(os.path.expanduser("~/.claude/strategy/dev-panel/live"), key + ".json")
    try:
        j = json.load(open(f))
    except Exception:
        return None
    rl = (j.get("payload") or {}).get("rate_limits") or {}
    lim = []
    for k, v in rl.items():
        if isinstance(v, dict) and v.get("used_percentage") is not None:
            lim.append({"name": LIVE_NAMES.get(k, k), "pct": v["used_percentage"], "reset": v.get("resets_at"), "sev": ""})
    lim.sort(key=lambda x: (x["name"] != "5 時間", x["name"] != "週の全体", x["name"]))
    return (j.get("at") or os.path.getmtime(f), lim) if lim else None


def account_of(d):
    """{name, plan, tier, mail, limits, fetched, extra, current}。読めなければ None。"""
    for f in (os.path.join(d, ".claude.json"), os.path.expanduser("~/.claude.json") if d == os.path.expanduser("~/.claude") else ""):
        if f and os.path.exists(f):
            try:
                j = json.load(open(f))
            except Exception:
                continue
            oa = j.get("oauthAccount") or {}
            if not oa:
                continue
            mail = ""  # 名前・メールは出さない（持ち主の決まり）
            cu = j.get("cachedUsageUtilization") or {}
            u = cu.get("utilization") or {}
            lim = []
            for x in u.get("limits") or []:
                sc = ((x.get("scope") or {}).get("model") or {}).get("display_name")
                name = {"weekly_all": "週の全体", "five_hour": "5 時間"}.get(x.get("kind"), x.get("kind"))
                if sc:
                    name = f"週の {sc}"
                lim.append({"name": name, "pct": x.get("percent") or 0, "reset": x.get("resets_at"), "sev": x.get("severity")})
            if not lim and (u.get("seven_day") or {}).get("utilization") is not None:
                lim.append({"name": "週の全体", "pct": u["seven_day"]["utilization"], "reset": u["seven_day"].get("resets_at"), "sev": ""})
            if (u.get("five_hour") or {}).get("utilization") is not None:
                lim.insert(0, {"name": "5 時間", "pct": u["five_hour"]["utilization"], "reset": u["five_hour"].get("resets_at"), "sev": ""})
            fetched = (cu.get("fetchedAtMs") or 0) / 1000
            lv = live_limits(d)  # ステータス行が数秒ごとに受けた値（statusline-tee.sh）。新しい方を使う
            if lv and lv[0] > fetched:
                names = {x["name"] for x in lv[1]}
                old_at = fetched
                lim = lv[1] + [dict(x, stale=old_at) for x in lim if x["name"] not in names]  # ライブにない枠は古い値のまま添える
                fetched = lv[0]
            ex = u.get("extra_usage") or {}
            return {"name": "", "plan": oa.get("planDisplayName") or oa.get("organizationType") or "?",
                    "tier": (oa.get("organizationRateLimitTier") or "").replace("default_", ""), "mail": mail,
                    "limits": lim, "fetched": fetched, "live": bool(lv and lv[0] >= fetched),
                    "extra": "追加利用 " + ("オン" if ex.get("is_enabled") else f"オフ（{ex.get('disabled_reason') or '-'}）") if ex else "",
                    "prices": j.get("additionalModelCostsCache") or {}, "current": d == os.path.abspath(CFG), "uuid": oa.get("accountUuid") or d}
    return None


TOK = {}  # ファイル → {"off": 読んだ所, "day": 日付, "seen": set, "agg": {model: [in, out, calls, $部品]}}


def today_tokens(dirs):
    """今日（この端末の 0 時から）の、モデルごとの使用量。advisor の Fable も入る。記録の実体が同じ置き場は 1 回だけ数える。"""
    day = datetime.now().strftime("%Y-%m-%d")
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    roots = list(dict.fromkeys(os.path.realpath(os.path.join(d, "projects")) for d in dirs))
    tot = {}
    for r in roots:
        for f in glob.glob(os.path.join(r, "*", "*.jsonl")) + glob.glob(os.path.join(r, "*", "*", "subagents", "**", "*.jsonl"), recursive=True):
            if os.path.getmtime(f) < midnight:
                continue
            st = TOK.get(f)
            if not st or st["day"] != day:
                st = TOK[f] = {"off": 0, "day": day, "seen": set(), "agg": {}}
            size = os.path.getsize(f)
            if size > st["off"]:
                with open(f, "rb") as fh:
                    fh.seek(st["off"])
                    chunk = fh.read(size - st["off"])
                keep = chunk.rfind(b"\n") + 1  # 書きかけの行は次に読む
                st["off"] += keep
                for ln in chunk[:keep].decode("utf-8", "ignore").splitlines():
                    if '"usage"' not in ln or '"assistant"' not in ln:
                        continue
                    try:
                        e = json.loads(ln)
                    except json.JSONDecodeError:
                        continue
                    m = e.get("message") or {}
                    if not m.get("usage") or m.get("id") in st["seen"]:
                        continue
                    try:
                        if datetime.fromisoformat((e.get("timestamp") or "").replace("Z", "+00:00")).timestamp() < midnight:
                            continue
                    except ValueError:
                        pass
                    st["seen"].add(m.get("id"))
                    for it in m["usage"].get("iterations") or [dict(m["usage"], type="message")]:
                        mod = it.get("model") if it.get("type") != "message" else m.get("model")
                        if not mod or mod.startswith("<"):
                            continue
                        a = st["agg"].setdefault(mod, [0, 0, 0, [0, 0, 0, 0]])
                        i_, cr, cw, o = (it.get("input_tokens") or 0, it.get("cache_read_input_tokens") or 0,
                                         it.get("cache_creation_input_tokens") or 0, it.get("output_tokens") or 0)
                        a[0] += i_ + cr + cw; a[1] += o; a[2] += 1
                        a[3] = [a[3][0] + i_, a[3][1] + cr, a[3][2] + cw, a[3][3] + o]
            for mod, a in st["agg"].items():
                t = tot.setdefault(mod, [0, 0, 0, [0, 0, 0, 0]])
                t[0] += a[0]; t[1] += a[1]; t[2] += a[2]
                t[3] = [x + y for x, y in zip(t[3], a[3])]
    return tot


def cost(prices, mod, parts):
    p = prices.get(mod)
    if not p:
        return None
    i, cr, cw, o = parts
    return (i * p["inputTokens"] + cr * p["promptCacheReadTokens"] + cw * p.get("promptCacheWrite1hTokens", p["promptCacheWriteTokens"])
            + o * p["outputTokens"]) / 1e6


def human(n):
    return f"{n/1e6:.1f}M" if n >= 1e6 else f"{n/1e3:.0f}k" if n >= 1e3 else str(n)


ACC = {"t": 0, "rows": [], "tok": {}}
PLAN = {"claude_max": "Max", "claude_pro": "Pro", "claude_team": "Team", "claude_enterprise": "Enterprise"}


def accounts():
    if time.time() - ACC["t"] > 10:
        dirs = config_dirs()
        rows = []
        by = {}
        for d in dirs:
            a = account_of(d)
            if not a:
                continue
            a["dir"] = d
            a["plan"] = PLAN.get(a["plan"], a["plan"])
            o = by.get(a["uuid"])
            if o:  # 同じアカウントは、使用中か新しく取った方を残す
                a["current"] = a["current"] or o["current"]
                if a["fetched"] < o["fetched"]:
                    o["current"] = a["current"]
                    continue
            by[a["uuid"]] = a
        rows = list(by.values())
        ACC.update(t=time.time(), rows=rows, tok=today_tokens(dirs))
    return ACC["rows"], ACC["tok"]


def until(iso):
    try:
        s = (float(iso) if isinstance(iso, (int, float)) else datetime.fromisoformat(iso).timestamp()) - time.time()
    except Exception:
        return ""
    return f"{s/86400:.1f} 日後" if s > 86400 else f"{s/3600:.0f} 時間後" if s > 3600 else f"{max(0, s)/60:.0f} 分後"


# ---- GitHub ----------------------------------------------------------------------
GH = {"t": 0, "issues": [], "prs": [], "repo": "", "ok": None}


def gh_refresh():
    if time.time() - GH["t"] < 60:
        return
    GH["t"] = time.time()
    if GH["ok"] is None:
        GH["ok"] = bool(shutil.which("gh")) and bool(sh("git", "remote"))
        GH["repo"] = sh("gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner") if GH["ok"] else ""
        GH["ok"] = bool(GH["repo"])
    if not GH["ok"]:
        return
    try:
        GH["issues"] = [{"key": f"#{i['number']}", "num": i["number"], "title": i["title"], "state": i["state"],
                         "labels": {l["name"] for l in i["labels"]}, "closedAt": i.get("closedAt"), "body": i.get("body") or "",
                         "started": False}
                        for i in json.loads(sh("gh", "issue", "list", "--state", "all", "--limit", "300", "--json",
                                               "number,title,state,labels,closedAt,body") or "[]")]
        GH["prs"] = json.loads(sh("gh", "pr", "list", "--state", "open", "--json", "number,title,headRefName,statusCheckRollup,reviewDecision,isDraft,mergeable") or "[]")
    except json.JSONDecodeError:
        pass


# ---- Linear ----------------------------------------------------------------------
LN = {"t": 0, "issues": [], "scope": "", "progress": None, "err": "", "key": None}
LIN_CFG = os.path.expanduser("~/.config/dev-panel/linear.json")  # {"<フォルダ>": {"team": "ENG", "project": "名前"}}


def linear_key():
    if LN["key"] is None:
        k = os.environ.get("LINEAR_API_KEY") or ""
        f = os.path.expanduser("~/.config/dev-panel/linear_key")
        if not k and os.path.exists(f):
            k = open(f).read().strip()
        LN["key"] = k
    return LN["key"]


MCP_DIR = os.path.join(STATE, "linear_mcp")  # Claude が MCP で読んで書き置く写し（キーなしで使える）


def mcp_file():
    return os.path.join(MCP_DIR, re.sub(r"[^A-Za-z0-9_.-]", "_", ROOT.strip("/")) + ".json")


def linear_on():
    return bool(linear_key()) or os.path.exists(mcp_file())


def linear_from_mcp():
    """写しの issue は MCP の list_issues の形（id・title・statusType・status・labels・completedAt・description）。"""
    f = mcp_file()
    try:
        m = os.path.getmtime(f)
        if LN.get("mcp_m") == m:
            return
        j = json.load(open(f))
        LN["mcp_m"] = m
        def lab(x):
            return {(v.get("name") if isinstance(v, dict) else str(v)) for v in (x.get("labels") or [])}
        LN["issues"] = [{"key": x["id"], "num": int(re.sub(r"\D", "", x["id"].split("-")[-1]) or 0), "title": x.get("title", ""),
                         "state": "CLOSED" if x.get("statusType") in ("completed", "canceled") else "OPEN",
                         "labels": lab(x), "closedAt": x.get("completedAt") or x.get("canceledAt"),
                         "body": x.get("description") or "", "started": x.get("statusType") == "started",
                         "stateName": x.get("status", ""), "canceled": x.get("statusType") == "canceled"} for x in j.get("issues", [])]
        LN["scope"] = j.get("scope") or "自分の担当"
        LN["progress"] = j.get("progress")
        LN["via"] = "MCP・" + datetime.fromtimestamp(m).strftime("%m/%d %H:%M") + " の写し"
        LN["err"] = ""
    except Exception as e:
        LN["err"] = "写しが読めない: " + str(e)[:60]


def linear_scope():
    """(team, project)。引数 > 設定ファイル > リポジトリの .dev-panel.json > ブランチ名・最近のコミットの ENG-12。"""
    team, proj = OPT.get("--linear-team", ""), OPT.get("--linear-project", "")
    for f in (LIN_CFG, os.path.join(ROOT, ".dev-panel.json")):
        try:
            j = json.load(open(f))
            j = j.get(ROOT, {}) if f == LIN_CFG else j.get("linear", {})
            team, proj = team or j.get("team", ""), proj or j.get("project", "")
        except Exception:
            pass
    if not team and not proj:
        ids = re.findall(LIN_ID, (sh("git", "branch", "--show-current").upper() + "\n" + sh("git", "log", "-30", "--format=%s %D").upper()))
        team = max(set(i.split("-")[0] for i in ids), key=lambda t: sum(i.startswith(t + "-") for i in ids)) if ids else ""
    return team, proj


def gql(query, var):
    req = urllib.request.Request("https://api.linear.app/graphql", json.dumps({"query": query, "variables": var}).encode(),
                                 {"Content-Type": "application/json", "Authorization": linear_key()})
    with urllib.request.urlopen(req, timeout=15) as r:
        j = json.load(r)
    if j.get("errors"):
        raise RuntimeError(j["errors"][0].get("message", "エラー"))
    return j["data"]


LIN_Q = """query($f: IssueFilter, $after: String) { issues(first: 250, after: $after, filter: $f) {
  pageInfo { hasNextPage endCursor }
  nodes { identifier number title description createdAt completedAt canceledAt priority
          state { type name } labels { nodes { name } } project { name progress } } } }"""


def linear_refresh():
    if not linear_key():
        if os.path.exists(mcp_file()):
            linear_from_mcp()
        return
    if time.time() - LN["t"] < 60:
        return
    LN["via"] = "API キー"
    LN["t"] = time.time()
    team, proj = linear_scope()
    f = {}
    if team:
        f["team"] = {"key": {"eq": team}}
    if proj:
        f["project"] = {"name": {"eq": proj}}
    if not f:
        f = {"assignee": {"isMe": {"eq": True}}}
    LN["scope"] = " / ".join(x for x in (team, proj) if x) or "自分の担当"
    try:
        nodes, after = [], None
        for _ in range(4):  # 最大 1,000 件
            d = gql(LIN_Q, {"f": f, "after": after})["issues"]
            nodes += d["nodes"]
            if not d["pageInfo"]["hasNextPage"]:
                break
            after = d["pageInfo"]["endCursor"]
        LN["issues"] = [{"key": n["identifier"], "num": n["number"], "title": n["title"],
                         "state": "CLOSED" if n["state"]["type"] in ("completed", "canceled") else "OPEN",
                         "labels": {l["name"] for l in n["labels"]["nodes"]}, "closedAt": n.get("completedAt") or n.get("canceledAt"),
                         "body": n.get("description") or "", "started": n["state"]["type"] == "started",
                         "stateName": n["state"]["name"], "canceled": n["state"]["type"] == "canceled"} for n in nodes]
        prj = next((n["project"] for n in nodes if n.get("project") and proj and n["project"]["name"] == proj), None)
        LN["progress"] = prj["progress"] if prj else None
        LN["err"] = ""
    except Exception as e:
        LN["err"] = str(e)[:80].replace(linear_key(), "…") if linear_key() else str(e)[:80]


def pr_state(p):
    ck = [x.get("conclusion") or x.get("state") or x.get("status") for x in (p.get("statusCheckRollup") or [])]
    if any(x in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED") for x in ck):
        st = c("31", "CI✗")
    elif any(x in ("PENDING", "IN_PROGRESS", "QUEUED", "EXPECTED") for x in ck):
        st = c("33", "CI…")
    elif ck:
        st = c("32", "CI✓")
    else:
        st = c("90", "CIなし")
    if p.get("mergeable") == "CONFLICTING":
        st += c("31", "・衝突")
    if p.get("isDraft"):
        st += c("90", "・下書き")
    rv = {"APPROVED": c("32", "・承認"), "CHANGES_REQUESTED": c("31", "・直し依頼")}.get(p.get("reviewDecision") or "", "")
    return f"[{st}{rv}]"


def pace(issues, order, by):
    """直近 7 日に閉じた数から、残りが済む見込み。"""
    now = datetime.now().astimezone()
    closed = [datetime.fromisoformat(i["closedAt"].replace("Z", "+00:00")) for i in issues if i["state"] == "CLOSED" and i.get("closedAt")]
    d1 = sum(1 for t in closed if (now - t).total_seconds() < 86400)
    d7 = sum(1 for t in closed if (now - t).total_seconds() < 7 * 86400)
    left = sum(1 for n in order if by[n]["state"] == "OPEN")
    per_day = d7 / 7
    eta = f"残り {left} 件・この速さで約 {left / per_day:.1f} 日" if per_day > 0 and left else (f"残り {left} 件" if left else "残りなし")
    return f"今日 {d1} 件・7 日で {d7} 件済（1 日 {per_day:.1f} 件）・{eta}"


def git_today():
    out = sh("git", "log", "--since=midnight", "--all", "--format=%h")
    lastc = sh("git", "log", "-1", "--format=%ct %s")
    n = len(out.splitlines()) if out else 0
    if not lastc:
        return ""
    t, subj = lastc.split(" ", 1)
    return f"今日のコミット {n}・最後 {ago(int(t))}「{subj}」"


# ---- 描く ------------------------------------------------------------------------
SOURCE = {"now": "github"}


def source_file():
    return state_file().replace(".json", ".source")


def load_source():
    v = OPT.get("--source")
    if not v:
        try:
            v = open(source_file()).read().strip()
        except Exception:
            v = ""
    SOURCE["now"] = v if v in ("github", "linear") else "github"


def set_source(v):
    SOURCE["now"] = v
    try:
        os.makedirs(STATE, exist_ok=True)
        open(source_file(), "w").write(v)
    except Exception:
        pass


def progress(issues, kind, active, branch):
    """1 つの出どころの進み。kind は "#"（GitHub）か "lin"（Linear）。"""
    by = {i["key"]: i for i in issues}
    part = {}
    for w in active:
        for n in w["issues"]:
            if n in by:
                part[n] = max(part.get(n, 0), w["frac"])
    if kind == "#":
        m = re.match(r"[\w.-]*?/?((?:\d+-)*\d+)", branch.split("/", 1)[-1]) if branch else None
        refs = [f"#{n}" for n in (m.group(1).split("-") if m else [])]
    else:
        refs = re.findall(LIN_ID, branch.upper()) if branch else []
    for n in refs:
        if n in by and by[n]["state"] == "OPEN":
            part.setdefault(n, 0.05)
    for i in issues:  # Linear の「進行中」は半分まで数える
        if i["started"] and i["state"] == "OPEN":
            part[i["key"]] = max(part.get(i["key"], 0), 0.5)
    pat = r"(#\d+)" if kind == "#" else LIN_ID
    plans = [i for i in issues if i["labels"] & PLAN_LABELS and i["state"] == "OPEN"]
    order = []
    for p in plans:
        for n in re.findall(pat, p["body"]):
            if n != p["key"] and n in by and n not in order and not by[n]["labels"] & PLAN_LABELS:
                order.append(n)
    basis = "計画の issue"
    if not order and issues:
        order = [i["key"] for i in sorted(issues, key=lambda i: i["num"]) if not i.get("canceled")]
        basis = "全 issue"
    score = sum(1.0 if by[n]["state"] == "CLOSED" else part.get(n, 0) for n in order)
    return {"issues": issues, "by": by, "order": order, "part": part, "basis": basis,
            "pct": score / len(order) if order else None}


def render():
    gh_refresh()
    linear_refresh()
    W = max(50, min(shutil.get_terminal_size((80, 40)).columns, 110))
    L = []

    def line(s=""):
        s = cut(s, W - 4)
        L.append("│ " + s + " " * max(0, W - 4 - wid(s)) + " │")

    def head(t):
        if len(L) > 1 and not plain(L[-1]).strip("│ "):
            pass
        elif len(L) > 1:
            L.append("│" + " " * (W - 2) + "│")
        t = f"─ {t} "
        L.append("├" + t + "─" * max(0, W - 2 - wid(t)) + "┤")

    ss = sessions()
    wfs = [w for s in ss for w in s["wfs"]]
    active = [w for w in wfs if w["finished"] is False]
    branch = sh("git", "branch", "--show-current")
    gh_issues = GH["issues"]
    gh, ln = progress(gh_issues, "#", active, branch), progress(LN["issues"], "lin", active, branch) if linear_on() else None
    src = SOURCE["now"] if SOURCE["now"] == "github" or ln else "github"
    if src == "github" and not gh_issues and ln and LN["issues"]:
        src = "linear"
    cur = ln if src == "linear" else gh
    issues, by, order, part, pct, basis = cur["issues"], cur["by"], cur["order"], cur["part"], cur["pct"], cur["basis"]
    lab = lambda i: i["labels"]
    L.append("┌" + "─" * (W - 2) + "┐")
    line(c("1;36", f"開発パネル  {GH['repo'] or os.path.basename(ROOT)}") + "  " + datetime.now().strftime("%H:%M:%S"))
    if branch:
        dirty = len([x for x in sh("git", "status", "--porcelain").splitlines() if x.strip()])
        line(c("90", f"{ROOT.replace(os.path.expanduser('~'), '~')}・{branch}・未コミット {dirty}"))
    else:
        line(c("90", ROOT.replace(os.path.expanduser("~"), "~")))

    tabs = []
    for name, key, d in (("GitHub", "github", gh), ("Linear", "linear", ln)):
        if d is None:
            continue
        v = "—" if d["pct"] is None else f"{d['pct']*100:.1f}%"
        t = f" {name} {v} "
        tabs.append(c("1;7", "[" + t + "]") if key == src else c("90", " " + t + " "))
    head("進み")
    line("  ".join(tabs) + c("90", "   キー g / l / Tab で切替" if ln is not None else ""))
    if ln is None:
        line(c("90", "Linear: 未接続（Claude に「Linear をパネルにつないで」と言うだけ。URL・キー不要）"))
    if src == "linear":
        line(c("90", f"Linear: {LN['scope']}（{LN.get('via', '')}）" + (f"・プロジェクトの進み（Linear の値） {LN['progress']*100:.0f}%" if LN["progress"] is not None else "")
               + (c("31", f"・取れない: {LN['err']}") if LN["err"] else "")))
    if pct is None:
        line(c("90", "issue なし（つながっていないか、issue がない）"))
    else:
        line(c("1", f"{pct*100:5.1f}%  ") + bar(pct, max(10, W - 14)))
        line(c("90", f"{basis} {sum(1 for n in order if by[n]['state']=='CLOSED')}/{len(order)} 済（作業中の分も途中まで数える）"))
        line(c("90", pace(issues, order, by)))
    if branch:
        g = git_today()
        if g:
            line(c("90", g))

    say = {}
    try:
        say = json.load(open(state_file()))
    except Exception:
        pass
    head("いま進めている物")
    if say.get("text"):
        line(c("1;33", "▶ ") + say["text"] + c("90", f"  ({say.get('at', '')})"))
    for w in active:
        line(c("33", f"{w['frac']*100:3.0f}%  ") + bar(w["frac"], 12) + "  " + w["desc"])
        steps = [c("1;33", f"▶{p}") if p in w["run"] else c("32", f"✓{p}") if p in w["done"] else c("90", f"○{p}") for p in w["phases"]]
        line("        " + "  →  ".join(steps))
    for p in GH["prs"][:3]:
        line(c("36", f"PR #{p['number']} ") + pr_state(p) + " " + p["title"])
    if not active and not say.get("text") and not GH["prs"]:
        line(c("90", "動いている作業なし"))

    warns = []
    if time.time() - LIVE_CHK["t"] > 60:  # Orca などが設定を戻したら入れ直す
        LIVE_CHK["t"] = time.time()
        if live_install(quiet=True):
            LIVE_CHK["fixed"] = time.time()
    if time.time() - LIVE_CHK["fixed"] < 600:
        warns.append("ステータス行の設定が戻されていたので、使用率の写しを入れ直した")
    for w in wfs:
        if w["finished"] is None:
            warns.append(f"作業が止まったまま（{ago(w['mtime'])}）: {w['desc']}")
        for a in w["agents"]:
            if a["t"] and time.time() - a["t"] > 600:
                warns.append(f"{a['phase']} {a['label']} が {ago(a['t'])} から書いていない")
    for p in GH["prs"]:
        if "CI✗" in plain(pr_state(p)) or "衝突" in plain(pr_state(p)):
            warns.append(f"PR #{p['number']} {plain(pr_state(p))}")
    if warns:
        head(c("1;31", f"注意 {len(warns)}"))
        for x in warns[:4]:
            line(c("31", "! ") + x)

    head("アカウント・プラン・使用状況")
    rows, tok = accounts()
    prices = next((r["prices"] for r in rows if r["prices"]), {})
    for a in sorted(rows, key=lambda r: not r["current"]):
        here = c("1;32", "◆ 使用中") if a["current"] else c("90", "◇ 待機  ")
        line(f"{here}   {c('1', a['plan'])}  {c('90', a['tier'])}   {c('90', 'プロファイル ' + os.path.basename(os.path.dirname(a['uuid']) if a['uuid'].endswith('/home') else a['uuid'])[:8])}")
        old = time.time() - a["fetched"] > 6 * 3600 if a["fetched"] else True
        for x in a["limits"]:
            gone = x["reset"] and until(x["reset"]) == "0 分後"
            if gone:
                line(c("90", f"           {x['name'] + ' ' * (10 - wid(x['name']))}  —   （戻った後の値はまだない）"))
                continue
            col = "31" if x["pct"] >= 80 else "33" if x["pct"] >= 50 else "32"
            line(f"           {x['name'] + ' ' * (10 - wid(x['name']))}" + c(col, f"{x['pct']:3.0f}%  ") + bar(x["pct"] / 100, 14)
                 + c("90", f"   戻り {until(x['reset'])}" if x["reset"] else "")
                 + c("90", f"（{ago(x['stale'])}の値）" if x.get("stale") else ""))
        if a["limits"]:
            line(c("90", f"           {'古い値・' if old else ''}{'ライブ・' if a.get('live') else ''}{ago(a['fetched'])}に取得{'　' + a['extra'] if a['extra'] else ''}"))
    line()
    if tok:
        line(c("1", "今日の使用量") + c("90", "（全アカウントの合計。≈$ は API の値段に直した目安）"))
        for mod, (i_, o, n, pp) in sorted(tok.items(), key=lambda kv: -kv[1][1])[:4]:
            usd = cost(prices, mod, pp)
            name = c("1;35", short_model(mod)) if "fable" in mod else short_model(mod)
            line(f"   {name:<10}   {n:>6,} 回   入 {human(i_):>6}   出 {human(o):>6}" + (f"   ≈ ${usd:,.0f}" if usd is not None else ""))
    else:
        line(c("90", "今日の使用量: まだない"))

    head(f"Claude のモデル / effort（設定の既定 {default_effort() or 'なし'}）")
    if not ss:
        line(c("90", "動いているセッションなし（30 分以内）"))
    for s in ss[:4]:
        live = time.time() - s["t"] < 90
        dot = c("32", "●") if live else c("90", "○")
        where = (s["cwd"] or "?").replace(os.path.expanduser("~"), "~")
        line(f"{dot} {c('1', short_model(s['model']))} / {c('1;35', s['effort'] or '?')}   {c('90', ago(s['t']))}   "
             + c("90", f"{s['id']} {where}"))
        u = s["ultra"]
        ul = (c("1;32", "ultracode ON") if u[0] else c("90", "ultracode OFF")) if u else c("90", "ultracode 印なし（OFF）")
        g = s["goal"]
        if g and g["met"]:
            gl = c("32", "goal 達成")
        elif g:
            gl = c("1;33", "goal 設定中")
        else:
            gl = c("90", "goal なし")
        line(f"   {ul}   {gl}" + (c("90", f"（最後の判定 {datetime.fromisoformat(g['t'].replace('Z', '+00:00')).astimezone():%H:%M}）") if g and g.get("t") else ""))
        if g:
            line("     条件: " + cut(g["cond"], W - 14))
            if not g["met"] and g.get("reason"):
                line(c("90", "     まだの理由: " + cut(g["reason"], W - 20)))
        for w in s["wfs"]:
            for a in w["agents"]:
                line(f"   └ {c('33', '▶ ' + a['phase'])} {a['label']}  {short_model(a['model'])} / {c('35', a['effort'] or '?')}"
                     + c("90", f"  {ago(a['t'])}" if a["t"] else ""))
        for a in s["subs"]:
            line(f"   └ {c('33', '▶')} {a['label']}  {short_model(a['model'])} / {c('35', a['effort'] or '?')}  {c('90', ago(a['t']))}")

    if order:
        head("この先の順番")
        shown = 0
        for n in order:
            i = by[n]
            if i["state"] == "CLOSED":
                continue
            p = part.get(n)
            mark = c("1;33", f"▶{p*100:3.0f}%") if p is not None else c("90", "  ○  ")
            wait = c("35", " [確認待ち]") if lab(i) & WAIT_LABELS else ""
            st = c("90", f" [{i['stateName']}]") if i.get("stateName") and i["started"] else ""
            line(f"{mark} {n} {i['title']}{st}{wait}")
            shown += 1
            if shown >= 7:
                break
    recent = sorted([i for i in issues if i["state"] == "CLOSED" and i.get("closedAt")], key=lambda i: i["closedAt"], reverse=True)[:3]
    fin = [w for w in wfs if w["finished"]][:2]
    if recent or fin:
        head("済（最近）")
        for i in recent:
            t = datetime.fromisoformat(i["closedAt"].replace("Z", "+00:00")).astimezone().strftime("%m/%d %H:%M")
            line(c("32", "✓ ") + c("90", t) + f" {i['key']} {i['title']}" + (c("90", "（取り消し）") if i.get("canceled") else ""))
        for w in fin[:1]:
            line(c("32", "✓ ") + c("90", "作業 ") + w["desc"])
    wait = [i for i in issues if i["state"] == "OPEN" and lab(i) & WAIT_LABELS]
    if wait:
        head(f"あなたの確認待ち {len(wait)}")
        for i in wait[:4]:
            line(c("35", f"{i['key']} ") + i["title"])
    L.append("└" + "─" * (W - 2) + "┘")
    L.append(c("90", f" 2 秒ごとに更新（issue は 60 秒）・{'g / l / Tab で GitHub と Linear を切り替え・' if ln is not None else ''}Ctrl+C で終わる"))
    return L


if CMD == "office":
    import office
    office.serve(sys.modules[__name__])
    sys.exit(0)

if "--once" in FLAGS:
    load_source()
    COLOR = COLOR and sys.stdout.isatty()
    print("\n".join(render()))
    sys.exit(0)

SELF = os.path.abspath(__file__)
BORN = os.path.getmtime(SELF)
load_source()
TTY = None
if sys.stdin.isatty():
    import termios, tty
    TTY = termios.tcgetattr(sys.stdin)
    tty.setcbreak(sys.stdin.fileno())
sys.stdout.write("\033[?1049h\033[?25l")
try:
    while True:
        if os.path.getmtime(SELF) != BORN:  # パネルの台本が更新されたら読み直す
            sys.stdout.write("\033[?25h\033[?1049l"); sys.stdout.flush()
            if TTY:
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, TTY)
            os.execv(sys.executable, [sys.executable, SELF] + sys.argv[1:])
        frame = render()
        sys.stdout.write("\033[H" + "\n".join(x + "\033[K" for x in frame) + "\033[J")
        sys.stdout.flush()
        end = time.time() + 2
        while time.time() < end:  # 2 秒待つ間にキーを受ける
            r = select.select([sys.stdin], [], [], end - time.time())[0] if TTY else time.sleep(end - time.time())
            if not r:
                break
            k = os.read(sys.stdin.fileno(), 8).decode(errors="ignore")
            nxt = {"g": "github", "l": "linear", "\t": "linear" if SOURCE["now"] == "github" else "github"}.get(k[:1].lower())
            if nxt:
                set_source(nxt)
                break
except KeyboardInterrupt:
    pass
finally:
    if TTY:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, TTY)
    sys.stdout.write("\033[?25h\033[?1049l")
