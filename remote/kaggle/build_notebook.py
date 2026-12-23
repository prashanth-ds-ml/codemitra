"""Builds the Kaggle notebook (D-060, D-061) with proxy.py embedded as is (a test checks they match).

Two uses, one notebook:
- by hand (`codemitra_kaggle_server.ipynb`, imported in the browser): prints the `codemitra remote set ...` line, runs until you
  stop the session;
- by CodeMitra (`codemitra kaggle start`): `build(auto={...})` puts CodeMitra's settings and token in the first cell, the notebook
  runs in the background, and CodeMitra reads its progress from the live log: lines `MITRA|<stage>|key=value|...`.
  It stops itself when CodeMitra says `mitra kaggle stop` (POST /<token>/mitra/stop) or after IDLE_MIN minutes unused.

    python remote/kaggle/build_notebook.py      (rewrites codemitra_kaggle_server.ipynb)
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

INTRO = """# CodeMitra on a Kaggle GPU

Runs Ollama on this notebook's GPU so CodeMitra on your laptop can use a bigger GPU at full context (CodeMitra D-060).

**Easiest:** you do not need to open this at all: `codemitra kaggle start` on your laptop uploads and runs it for you.

**By hand:** Settings (right panel) → *Accelerator* **GPU T4 x2** · *Internet* **On** (needs a verified phone).
Then **Run All** and keep this tab open. The tunnel cell prints one line to paste on your laptop:

    codemitra remote set https://<name>.trycloudflare.com/<token> --ctx 262144

**When you are done:** stop the session (power button, top right) to save your weekly GPU hours, and on the laptop
run `codemitra remote off`. A session ends by itself after 12 hours; the URL changes every session.

The token is new every session and is part of the URL: anyone without it gets 404. Your code and prompts pass through
this Kaggle machine and Cloudflare's tunnel."""

SETTINGS_MANUAL = """# Settings: the model and the context CodeMitra will use (qwen3.5's maximum is 256K)
MODEL = "qwen3.5:latest"
CONTEXT = 262144
PORT = 8000
IDLE_MIN = 0  # by hand: run until you stop the session

import secrets
TOKEN = secrets.token_urlsafe(24)
BY_HAND = True  # the line to paste on your laptop is printed with the token (only this log has it)
"""

SETTINGS_AUTO = """# Settings from CodeMitra (`codemitra kaggle start`): this private notebook holds this session's token
MODEL = {model!r}
CONTEXT = {ctx}
PORT = 8000
IDLE_MIN = {idle_min}  # stops itself when CodeMitra has not used it for this long (saves your GPU hours)
TOKEN = {token!r}
BY_HAND = False  # CodeMitra has the token: the log never shows it
"""

SAY = """
import time as _time
T0 = _time.time()  # E-222 / I-42: every stage line says when it happened, so a slow start shows which stage is slow


def say(stage, **kw):
    # one line CodeMitra reads from the live log: MITRA|stage|key=value (no quotes, pipes or backslashes in values)
    kw.setdefault("t", round(_time.time() - T0))
    clean = lambda v: str(v).replace("|", "/").replace('"', "'").replace("\\\\", "/").replace("\\n", " ")
    print("MITRA|" + stage + "".join(f"|{k}={clean(v)}" for k, v in kw.items()), flush=True)

say("started", model=MODEL, context=CONTEXT)
print("model", MODEL, "| context", CONTEXT)

# E-136: if the server is not ready READY_MAX_MIN minutes after the start (a stuck download, ...), the notebook stops
# itself, so a stuck run cannot use the GPU hours up to Kaggle's time limit (the idle stop starts only when ready)
import os, signal, subprocess, threading, time
READY_MAX_MIN = 45
READY_FILE = "/kaggle/working/ready"
if os.path.exists(READY_FILE):
    os.remove(READY_FILE)

def _ready_watchdog():
    t0 = time.time()
    while time.time() - t0 < READY_MAX_MIN * 60:
        if os.path.exists(READY_FILE):
            return
        time.sleep(15)
    say("error", detail=f"not ready after {READY_MAX_MIN} min, so it stopped itself to save your GPU hours")
    time.sleep(5)
    subprocess.run(["pkill", "-P", str(os.getpid())])
    os.kill(os.getpid(), signal.SIGKILL)

threading.Thread(target=_ready_watchdog, daemon=True).start()"""

INSTALL = """# Install Ollama (a 1.5 GB download, usually 1-3 minutes) and show the GPUs. E-136: each step has a time limit and
# the download is tried twice; if it still fails the run ends with the reason instead of waiting
import shutil
# E-137: internet first, in seconds. Kaggle gives a notebook internet only once the account's phone is verified; without
# it the install below can only time out (issue #13: "curl: (28) Resolving timed out" after 7 minutes)
try:
    _r = subprocess.run(["curl", "-sS", "-o", "/dev/null", "--max-time", "20", "https://ollama.com"],
                        capture_output=True, text=True, timeout=40)
    _net_problem = "" if _r.returncode == 0 else (_r.stderr.strip() or f"curl exit {_r.returncode}")[-160:]
except Exception as exc:
    _net_problem = f"{type(exc).__name__}: {exc}"[-160:]
say("net", ok=not _net_problem)
if _net_problem:
    say("error", detail="no internet on this notebook: " + _net_problem)
    raise SystemExit("No internet on this notebook. On kaggle.com: your picture -> Settings -> Phone verification, "
                     "then start again.")
say("installing", gb=1.5)

def _sh(cmd, minutes):
    try:
        with open("/kaggle/working/install.log", "a") as log:
            return subprocess.run(cmd, shell=True, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=minutes * 60).returncode == 0
    except subprocess.TimeoutExpired:
        print(f"timed out after {minutes} min: {cmd[:60]}", flush=True)
        return False

_sh("apt-get -qq update && apt-get -qq install -y zstd pciutils lshw", 5)
for attempt in (1, 2):
    t0 = time.time()
    if _sh("curl -fsSL --retry 2 --connect-timeout 30 https://ollama.com/install.sh | sh", 12) and shutil.which("ollama"):
        print(f"Ollama installed in {time.time() - t0:.0f} s", flush=True)
        break
    print(f"installing Ollama: attempt {attempt} failed after {time.time() - t0:.0f} s", flush=True)
else:
    lines = [l.strip() for l in open("/kaggle/working/install.log", errors="replace").read().splitlines() if l.strip()]
    say("error", detail="could not install Ollama (tried twice): " + (lines[-1][-160:] if lines else "no output"))
    raise SystemExit("could not install Ollama: see /kaggle/working/install.log")
!nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv"""

START = """# Start Ollama: flash attention + q8_0 KV cache (half the context memory), one model kept loaded
import json, os, subprocess, time, urllib.request

def api(path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("http://127.0.0.1:11434" + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")

env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_CONTEXT_LENGTH=str(CONTEXT),
           OLLAMA_FLASH_ATTENTION="1", OLLAMA_KV_CACHE_TYPE="q8_0", OLLAMA_KEEP_ALIVE="-1",
           OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1")
ollama_log = open("/kaggle/working/ollama.log", "w")
ollama = subprocess.Popen(["ollama", "serve"], env=env, stdout=ollama_log, stderr=subprocess.STDOUT)
for _ in range(60):
    try:
        print("Ollama", api("/api/version")["version"], "is up")
        break
    except Exception:
        time.sleep(1)
else:
    say("error", detail="Ollama did not start")
    raise SystemExit("Ollama did not start: see /kaggle/working/ollama.log")"""

PULL = """# Download the model (a few minutes) and load it once at the full context, so CodeMitra's first call is fast
say("pulling", model=MODEL)
!ollama pull {MODEL}
# Quick win 3 (ollama#14493): the same weights with the qwen3-coder renderer and parser, as MODEL-coderparse, to compare
mf = subprocess.run(["ollama", "show", "--modelfile", MODEL], capture_output=True, text=True, timeout=120).stdout
if "RENDERER qwen3.5" in mf:
    with open("/kaggle/working/Modelfile.coderparse", "w") as f:
        f.write(mf.replace("RENDERER qwen3.5", "RENDERER qwen3-coder").replace("PARSER qwen3.5", "PARSER qwen3-coder"))
    name, _, tag = MODEL.partition(":")
    made = subprocess.run(["ollama", "create", f"{name}-coderparse:{tag or 'latest'}", "-f",
                           "/kaggle/working/Modelfile.coderparse"], capture_output=True, text=True, timeout=300)
    print("coderparse variant:", "made" if made.returncode == 0 else (made.stderr or made.stdout)[-200:])
say("loading", model=MODEL, context=CONTEXT)
t0 = time.time()
api("/api/generate", {"model": MODEL, "prompt": "Say ok.", "stream": False,
                      "options": {"num_ctx": CONTEXT}, "keep_alive": -1}, timeout=1800)
for m in api("/api/ps").get("models", []):
    size, vram = m.get("size", 0), m.get("size_vram", 0)
    where = "fully on GPU" if vram >= size else f"{100 * vram / max(size, 1):.0f}% on GPU (the rest on CPU: slower)"
    print(f"{m['name']}: {size / 1e9:.1f} GB at {m.get('context_length')} context, {where}, "
          f"loaded in {time.time() - t0:.0f} s")
    say("loaded", model=m["name"], gb=round(size / 1e9, 1), context=m.get("context_length"), where=where,
        seconds=round(time.time() - t0))
!nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv"""

# Must-have 10 (D-077): general web search by SearXNG, a metasearch engine, on this notebook (Kaggle's internet, not
# the laptop's IP). Installed in its own venv in the background while the model downloads; never stops the model.
SEARX_SETTINGS = """use_default_settings: true
server:
  secret_key: "{secret}"
  bind_address: "127.0.0.1"
  port: 8888
  limiter: false
  public_instance: false
search:
  formats: [html, json]
"""

SEARX_START = '''# Web search for CodeMitra: SearXNG (metasearch) in its own venv, started in the background (about 2 minutes)
import secrets as _secrets
SEARX_SCRIPT = """set -e
cd /kaggle/working
git clone -q --depth 1 https://github.com/searxng/searxng searxng-src
python -m pip install -q uv 2>/dev/null || python -m pip install -q --break-system-packages uv
python -m uv venv -q sxvenv
python -m uv pip install -q --python sxvenv/bin/python -r searxng-src/requirements.txt
cd searxng-src
SEARXNG_SETTINGS_PATH=/kaggle/working/searx/settings.yml exec ../sxvenv/bin/python -m searx.webapp
"""
searx = None
try:  # web search is extra: nothing here may stop the model from starting
    os.makedirs("/kaggle/working/searx", exist_ok=True)
    with open("/kaggle/working/searx/settings.yml", "w") as f:
        f.write(SEARX_SETTINGS.format(secret=_secrets.token_hex(16)))
    searx = subprocess.Popen(["bash", "-c", SEARX_SCRIPT], stdout=open("/kaggle/working/searx.log", "w"),
                             stderr=subprocess.STDOUT)
    print("SearXNG is installing in the background (log: /kaggle/working/searx.log)")
except Exception as exc:
    print("⚠ web search not started:", exc)'''

SEARX_CHECK = '''# Check web search once (an engine test): CodeMitra uses it only if this passed; the model works either way
search_ok, search_n = False, 0
for _ in range(60 if searx is not None else 0):
    if searx.poll() is not None:
        break
    try:
        with urllib.request.urlopen("http://127.0.0.1:8888/search?q=python+programming&format=json", timeout=20) as r:
            found = json.loads(r.read().decode()).get("results", [])
        search_n, search_ok = len(found), len(found) > 0
        if search_ok:
            break
    except Exception:
        pass
    time.sleep(5)
if search_ok:
    print(f"✓ web search works: {search_n} results for a test query")
    say("search", ok=True, results=search_n)
else:
    try:
        tail = open("/kaggle/working/searx.log").read()[-400:]
    except Exception:
        tail = ""
    print("⚠ web search did not start (CodeMitra uses its own sources instead):", tail)
    say("search", ok=False, detail=tail[-150:])'''

PROXY_HEAD = "%%writefile /kaggle/working/proxy.py\n"

TUNNEL = """# Start the token proxy and a Cloudflare quick tunnel (no account needed), then print the line for your laptop
import re, sys, threading
say("tunnel")
proxy = subprocess.Popen([sys.executable, "/kaggle/working/proxy.py", TOKEN, str(PORT), "127.0.0.1:11434",
                          "/kaggle/working"],
                         stdout=open("/kaggle/working/proxy.log", "w"), stderr=subprocess.STDOUT)
!wget -q -O /kaggle/working/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
!chmod +x /kaggle/working/cloudflared
import queue
import urllib.parse
ADDRESS_MIN = 15      # how long to try for an address that works
NEXT_TUNNEL_S = 180   # an address that does not work after this: open one more next to it (at most 3)


def open_tunnel(n):
    # a Cloudflare quick tunnel -> (its process, its address or None)
    proc = subprocess.Popen(["/kaggle/working/cloudflared", "tunnel", "--url", f"http://127.0.0.1:{PORT}",
                             "--no-autoupdate"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines, log = queue.Queue(), open(f"/kaggle/working/tunnel{n}.log", "w")
    # audit: a bare readline() blocks past the 90 s when cloudflared prints nothing
    threading.Thread(target=lambda: [lines.put(l) for l in proc.stdout], daemon=True).start()
    end, found = time.time() + 90, None
    while time.time() < end and found is None:
        try:
            line = lines.get(timeout=max(0.1, end - time.time()))
        except queue.Empty:
            break
        log.write(line)
        found = re.search(r"https://[a-z0-9-]+\\.trycloudflare\\.com", line)
    threading.Thread(target=lambda: [log.write(lines.get()) for _ in iter(int, 1)], daemon=True).start()
    return proc, found.group(0) if found else None


def published(address):
    # whether Cloudflare's own DNS knows the name; asked first over https, because looking a name up too early makes
    # the computer remember for minutes that it does not exist
    host = address.split("//")[1]
    ask = urllib.request.Request("https://cloudflare-dns.com/dns-query?type=A&name=" + urllib.parse.quote(host),
                                 headers={"accept": "application/dns-json"})
    try:
        with urllib.request.urlopen(ask, timeout=10) as r:
            return bool(json.loads(r.read().decode()).get("Answer"))
    except Exception:
        return True  # cannot ask: try the address itself


def works(address):
    try:
        with urllib.request.urlopen(f"{address}/{TOKEN}/api/tags", timeout=15) as r:
            return r.status == 200
    except Exception:
        return False


# E-330: "ready" is said only for an address that answers. New addresses took 8 minutes to work (23 Dec 2026)
tunnels, opened, tries, public, t0 = [], 0.0, 0, None, time.time()
while public is None and time.time() - t0 < ADDRESS_MIN * 60:
    if tries < 3 and (not tunnels or time.time() - opened > NEXT_TUNNEL_S):
        tries, opened = tries + 1, time.time()
        proc, address = open_tunnel(tries)
        if address:
            tunnels.append((proc, address))
            say("address", n=tries)
        else:
            proc.kill()
    if not tunnels and tries >= 3:
        break
    for proc, address in tunnels:
        if proc.poll() is None and published(address) and works(address):
            tunnel, public = proc, address
            break
    else:
        time.sleep(5)
if public is None:
    say("error", detail=f"Cloudflare gave no working address in {(time.time() - t0) / 60:.0f} min; start it again")
    raise SystemExit("No working tunnel address: see /kaggle/working/tunnel1.log")
for proc, _ in tunnels:
    if proc is not tunnel:
        proc.kill()
URL = f"{public}/{TOKEN}"
print(f"✓ the tunnel works after {time.time() - t0:.0f} s")
open(READY_FILE, "w").close()  # E-136: the watchdog stands down; the idle stop below takes over
say("ready", url=public, model=MODEL, context=CONTEXT)  # the token is not printed: CodeMitra already has it
print()
if BY_HAND:
    print("On your laptop, run:")
    print()
    print(f"    codemitra remote set {URL} --ctx {CONTEXT}")
    print()
    print("then start CodeMitra. Keep this tab open.")
else:  # audit 2026-12-10: the automatic run printed the token into the Kaggle log
    print("CodeMitra connects by itself (it has the token). Keep this tab open.")"""

WATCH = """# Keep the session alive and show its state every 5 minutes. Stops when CodeMitra says `codemitra kaggle stop`, or after
# IDLE_MIN minutes without a model request (0 = never), and then shuts everything down: the Kaggle run ends.
started = last_seen = time.time()
reason, next_report = "", 0.0
while not reason:
    if os.path.exists("/kaggle/working/stop"):
        reason = "codemitra kaggle stop"
    elif os.path.exists("/kaggle/working/last_request"):
        last_seen = max(last_seen, os.path.getmtime("/kaggle/working/last_request"))
    if not reason and IDLE_MIN and time.time() - last_seen > IDLE_MIN * 60:
        reason = f"idle {IDLE_MIN} min"
    if not reason and (ollama.poll() is not None or tunnel.poll() is not None):
        reason = "ollama or the tunnel stopped"
    if time.time() >= next_report:
        try:
            ps = api("/api/ps").get("models", [])
            loaded = ", ".join(f"{m['name']} {m.get('size_vram', 0) / 1e9:.1f} GB on GPU" for m in ps) or "none loaded"
        except Exception as exc:
            loaded = f"Ollama not answering: {exc}"
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=30).stdout.strip().replace("\\n", " | ")
        idle = int((time.time() - last_seen) / 60)
        print(time.strftime("%H:%M"), "·", loaded, "· GPU", gpu, f"· idle {idle} min", flush=True)
        say("alive", idle_min=idle, up_min=int((time.time() - started) / 60))
        next_report = time.time() + 300
    time.sleep(15)
say("stopping", reason=reason, up_min=int((time.time() - started) / 60))
for p in (tunnel, proxy, ollama, searx):
    if p is not None:
        p.terminate()
print("stopped:", reason)"""


def _code(src: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": src.splitlines(keepends=True)}


def build(auto: dict | None = None) -> dict:
    """The notebook. `auto` = {"model", "ctx", "token", "idle_min"} when CodeMitra starts it (`codemitra kaggle start`)."""
    proxy = (HERE / "proxy.py").read_text(encoding="utf-8")
    settings = (SETTINGS_AUTO.format(model=auto["model"], ctx=int(auto["ctx"]), token=auto["token"],
                                     idle_min=int(auto.get("idle_min", 30)))
                if auto else SETTINGS_MANUAL) + SAY + f"\nSEARX_SETTINGS = {SEARX_SETTINGS!r}"
    cells = [{"cell_type": "markdown", "metadata": {}, "source": INTRO.splitlines(keepends=True)},
             _code(settings), _code(INSTALL), _code(START), _code(SEARX_START), _code(PULL), _code(SEARX_CHECK),
             _code(PROXY_HEAD + proxy), _code(TUNNEL), _code(WATCH)]
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                        "name": "python3"},
                                         "language_info": {"name": "python"}},
            "nbformat": 4, "nbformat_minor": 5}


if __name__ == "__main__":
    out = HERE / "codemitra_kaggle_server.ipynb"
    out.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", out)
