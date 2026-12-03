"""バーチャルオフィス: 動いている Claude（親のセッション・workflow・サブエージェント）を 1 人 1 キャラで見せる。

panel.py office [フォルダ] [--port=8790] [--no-open] から呼ばれる。読むだけ。
/state.json を 3 秒ごとに作り、office.html がそれを描く。
"""
import http.server, json, os, re, shutil, subprocess, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))

# 道具の名前 → 吹き出し
TOOL_SAY = [
    (r"^Bash$", "コマンド中"), (r"^(Read|NotebookRead)$", "読んでる"), (r"^(Edit|Write|NotebookEdit)$", "書いてる"),
    (r"^(Grep|Glob|ToolSearch)$", "探してる"), (r"^(Agent|Workflow|SendMessage)$", "指示出し中"),
    (r"^(WebFetch|WebSearch)$", "調べもの"), (r"claude-in-chrome|browser", "ブラウザ操作"), (r"^advisor$", "相談中"),
    (r"^StructuredOutput$", "報告を提出"), (r"^AskUserQuestion$", "質問待ち"), (r"^(Skill)$", "手順書を読む"),
    (r"^mcp__", "外の道具"), (r"^TodoWrite|Task", "段取り中"),
]
LIMIT = re.compile(r"hit your (weekly|session|usage) limit|out of usage credits|rate limit", re.I)


def tool_say(name):
    for pat, say in TOOL_SAY:
        if re.search(pat, name or ""):
            return say
    return name or ""


def last_action(path, mod):
    """記録の末尾から、最後の道具とその一言・上限に当たったかを拾う。"""
    text = mod.tail(path, 200_000)
    out = {"tool": "", "say": "", "detail": "", "limit": False, "ended": False}
    lines = text.splitlines()[1:]  # 頭は途中から切れているかもしれない
    for ln in reversed(lines[-80:]):
        try:
            e = json.loads(ln)
        except Exception:
            continue
        msg = e.get("message") or {}
        cont = msg.get("content")
        if e.get("type") == "assistant" and isinstance(cont, list):
            for part in reversed(cont):
                if part.get("type") == "tool_use":
                    inp = part.get("input") or {}
                    d = inp.get("description") or inp.get("label") or ""
                    if not d and inp.get("file_path"):
                        d = os.path.basename(inp["file_path"])
                    if not d and inp.get("pattern"):
                        d = str(inp["pattern"])
                    out.update(tool=part.get("name", ""), say=tool_say(part.get("name", "")), detail=str(d)[:40])
                    break
                if part.get("type") == "text" and LIMIT.search(part.get("text", "")):
                    out["limit"] = True
            if out["tool"] or out["limit"]:
                break
    tail_txt = "\n".join(lines[-6:])
    if LIMIT.search(tail_txt):
        out["limit"] = True
    return out


def state(mod):
    now = time.time()
    people = []  # 1 人 = 1 キャラ
    rooms = []

    def person(pid, role, label, model, effort, t, path, room):
        act = last_action(path, mod) if path and os.path.exists(path) else {"tool": "", "say": "", "detail": "", "limit": False}
        idle = now - (t or 0)
        mood = "work" if idle < 90 else ("wait" if idle < 600 else "sleep")
        if act["limit"]:
            mood = "limit"
        people.append({"id": pid, "role": role, "label": label, "model": mod.short_model(model), "effort": effort or "",
                       "idle": int(idle), "mood": mood, "room": room, **{k: act[k] for k in ("tool", "say", "detail")}})

    for s in mod.sessions():
        rid = "s-" + s["id"]
        rooms.append({"id": rid, "kind": "session", "title": f"セッション {s['id']}", "sub": os.path.basename(s["cwd"] or ""),
                      "goal": (s.get("goal") or {}).get("cond", ""), "ultra": bool(s.get("ultra") and s["ultra"][0])})
        person(rid + "-boss", "boss", "親（あなたの相棒）", s["model"], s["effort"], s["t"], s.get("path"), rid)
        for i, a in enumerate(s["subs"]):
            person(f"{rid}-sub{i}", "sub", a["label"], a["model"], a["effort"], a["t"], a.get("path"), rid)
        for w in s["wfs"]:
            wid = "w-" + re.sub(r"\W", "", w["desc"])[:24] + str(int(w["mtime"]))
            status = "done" if w["finished"] else ("stuck" if w["finished"] is None else "run")
            rooms.append({"id": wid, "kind": "workflow", "parent": rid, "title": w["desc"], "phases": w["phases"],
                          "done": sorted(w["done"]), "run": sorted(w["run"]), "frac": round(w["frac"], 3), "status": status})
            for i, a in enumerate(w["agents"]):
                person(f"{wid}-a{i}", "agent", a["label"] or a["phase"], a["model"], a["effort"], a["t"], a.get("path"), wid)
    now_line = {}
    try:
        now_line = json.load(open(mod.state_file()))
    except Exception:
        pass
    return {"root": mod.ROOT, "name": os.path.basename(mod.ROOT), "now": now_line.get("text", ""),
            "now_at": now_line.get("at", ""), "time": time.strftime("%H:%M:%S"), "rooms": rooms, "people": people}


CACHE = {"t": 0, "data": b"{}"}
LOCK = threading.Lock()


def serve(mod):
    port = int(mod.OPT.get("--port", "8790"))
    mod.load_source()
    mod.COLOR = True

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith("/state.json"):
                with LOCK:
                    if time.time() - CACHE["t"] > 2.5:
                        try:
                            CACHE["data"] = json.dumps(state(mod), ensure_ascii=False).encode()
                        except Exception as ex:  # 記録の読み違いで止めない
                            CACHE["data"] = json.dumps({"error": str(ex), "rooms": [], "people": []}).encode()
                        CACHE["t"] = time.time()
                    body, ctype = CACHE["data"], "application/json; charset=utf-8"
            elif self.path.startswith("/panel.txt"):  # 元の表示（色は ANSI のまま。ページが色に直す）
                with LOCK:
                    if time.time() - CACHE.get("pt", 0) > 1.8:
                        m = re.search(r"cols=(\d+)", self.path)
                        if m:  # ページの幅に合わせる（render は COLUMNS を見る）
                            os.environ["COLUMNS"] = str(max(50, min(int(m.group(1)), 110)))
                        try:
                            CACHE["panel"] = "\n".join(mod.render()).encode()
                        except Exception as ex:
                            CACHE["panel"] = f"元の表示を作れなかった: {ex}".encode()
                        CACHE["pt"] = time.time()
                    body, ctype = CACHE["panel"], "text/plain; charset=utf-8"
            elif self.path.startswith("/chars/"):  # 持ち主が置いた画像のキャラ（chars/*.png|gif|webp）
                d = os.path.join(HERE, "chars")
                name = os.path.basename(self.path.split("?")[0])
                if name == "list.json":
                    files = sorted(f for f in os.listdir(d) if f.lower().endswith((".png", ".gif", ".webp"))) if os.path.isdir(d) else []
                    body, ctype = json.dumps(files, ensure_ascii=False).encode(), "application/json; charset=utf-8"
                else:
                    from urllib.parse import unquote
                    fp = os.path.join(d, os.path.basename(unquote(name)))
                    if not os.path.isfile(fp):
                        self.send_response(404); self.end_headers(); return
                    ext = fp.rsplit(".", 1)[-1].lower()
                    body, ctype = open(fp, "rb").read(), {"png": "image/png", "gif": "image/gif", "webp": "image/webp"}[ext]
            elif self.path.split("?")[0] in ("/", "/index.html"):
                body, ctype = open(os.path.join(HERE, "office.html"), "rb").read(), "text/html; charset=utf-8"
            else:
                self.send_response(404); self.end_headers(); return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{port}/"
    print(f"バーチャルオフィス: {url}（Ctrl+C で止める）", flush=True)
    if "--no-open" not in mod.FLAGS:
        orca = os.environ.get("ORCA_CLI_COMMAND") or "/Applications/Orca.app/Contents/Resources/bin/orca"
        if os.path.exists(orca) or shutil.which(orca):
            subprocess.Popen([orca, "tab", "create", "--url", url, "--split", "right", "--json"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
