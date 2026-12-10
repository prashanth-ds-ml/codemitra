from __future__ import annotations

import ctypes
import getpass
import json
import os
import pathlib
import re
import subprocess
import sys
from dataclasses import dataclass

try:
    import psutil
except ImportError:
    psutil = None

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

try:
    import tomli_w
except ImportError:
    tomli_w = None

_TOML_NAME = "codemitra.toml"
_LOCAL_TOML_NAME = "local.toml"
_RULES_NAME = "CODEMITRA.md"
_USER_CONFIG_DIR = pathlib.Path.home() / ".config" / "codemitra"
_USER_CONFIG_FILE = _USER_CONFIG_DIR / "codemitra.toml"
_PROJECT_ROOT_MARKERS = (
    _TOML_NAME,
    "pyproject.toml",
    ".git",
)
_DEFAULT_INSTRUCTION_FILES = [
    "AGENTS.md",
    "CLAUDE.md",
    ".codemitra/instructions.md",
    ".github/copilot-instructions.md",
]
_DEFAULT_SKILL_DIRS = [
    "skills",
    ".codemitra/skills",
]
_DEFAULT_PLUGIN_DIRS = [
    "plugins",
    ".codemitra/plugins",
]
# Total size of all project notes put in the prompt. Small models have small
# contexts, so notes share one budget; the most specific files win it.
PROJECT_NOTES_BUDGET_BYTES = 12_000
_NOTES_CUT_LINE = "[... cut: CodeMitra's project-notes budget is 12,000 bytes]"
_BYTES_PER_GIB = 1024 ** 3

_DEFAULTS: dict = {
    "model": "",          # legacy fallback; prefer local_model
    "local_model": "",    # empty = prompt user to pick at startup
    "codegen_model": "",  # empty = use local_model for code generation too
    "agent_models": {  # empty = the model you picked (E-015)
        "planner": "",
        "prd": "",
        "task": "",
        "coder": "",
        "tester": "",
        "reviewer": "",
        "docs": "",
        "decision": "",
    },
    "temperature": 0.2,
    "session_mode": "approve",
    "work_mode": "builder",
    "show_reasoning": False,
    "memory_enabled": False,
    "require_diff_approval": True,
    "auto_compact_threshold": 0,      # 0 = 80% of num_ctx (E-046); a number caps it lower
    "num_ctx": 0,                     # 0 = per model, measured on this machine (D-033); set a number to override
    "gpu_layers": "auto",             # "auto" | 0 (CPU only) | -1 (full GPU) | N (N layers)
    "ollama_api_key": "",
    "ollama_local_base_url": "http://localhost:11434",
    "ollama_cloud_base_url": "https://ollama.com",
    "allowed_roots": [],
    "disabled_tools": [],
    "disabled_commands": [],
    "policy_path": "",
    "instruction_files": list(_DEFAULT_INSTRUCTION_FILES),
    "skill_dirs": list(_DEFAULT_SKILL_DIRS),
    "playbook_dirs": ["playbooks", ".codemitra/playbooks"],
    "plugin_dirs": list(_DEFAULT_PLUGIN_DIRS),
}


@dataclass(frozen=True)
class LocalModelInfo:
    name: str
    size_text: str = ""
    size_gib: float | None = None
    recommended: bool = True
    placement: str = "gpu"   # "gpu" | "split" | "cpu"
    capabilities: tuple[str, ...] = ()
    compatible: bool = True  # a chat model with native tool calling (or unknown)
    context: int = 0         # num_ctx CodeMitra uses for it (D-033)


@dataclass(frozen=True)
class GpuMemoryInfo:
    total_gib: float
    used_gib: float
    free_gib: float
    gpu_name: str | None = None

    @property
    def usage_pct(self) -> int:
        if self.total_gib <= 0:
            return 0
        return min(100, max(0, int(round((self.used_gib / self.total_gib) * 100))))


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    name: str
    memory_gib: float | None = None
    cpu_pct: float | None = None
    command: str = ""
    gpu_memory_gib: float | None = None
    owner: str = ""
    category: str = "process"


def _load_dotenv(path: pathlib.Path) -> dict[str, str]:
    """Load simple KEY=VALUE pairs from a .env file if present."""
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")  # audit: a non-UTF-8 .env crashed the start
    except OSError:
        return {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _load_project_instructions(root: pathlib.Path, entries) -> list[dict[str, str]]:
    """Load configured project instruction files from inside the workspace."""
    if not entries:
        return []
    if isinstance(entries, str):
        entries = [entries]

    loaded: list[dict[str, str]] = []
    seen: set[pathlib.Path] = set()
    for raw_entry in entries:
        entry = str(raw_entry).strip()
        if not entry:
            continue
        path = pathlib.Path(entry)
        target = path if path.is_absolute() else root / path
        try:
            resolved = target.resolve()
            resolved.relative_to(root.resolve())
        except (OSError, ValueError):
            continue
        if resolved in seen or not resolved.is_file():
            continue
        try:
            text = resolved.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        loaded.append(
            {
                "path": str(resolved.relative_to(root.resolve())),
                "content": text,
            }
        )
        seen.add(resolved)
    return _apply_notes_budget(loaded)


def _notes_rank(path: str) -> int:
    """Lower = more specific, kept first when the budget is tight.

    .codemitra/ files are written for CodeMitra itself; files at the workspace root
    (AGENTS.md, CLAUDE.md) are for any agent on this project; files in other
    folders (.github/copilot-instructions.md) target other tools and go first.
    """
    parts = pathlib.PurePath(path).parts
    if parts and parts[0] == ".codemitra":
        return 0
    if len(parts) == 1:
        return 1
    return 2


def _cut_to_bytes(text: str, room: int) -> str | None:
    """Cut `text` so it plus the cut line fits in `room` bytes; None if nothing useful fits."""
    room -= len(_NOTES_CUT_LINE.encode("utf-8")) + 1  # +1 for the newline before it
    if room <= 0:
        return None
    head = text.encode("utf-8")[:room].decode("utf-8", errors="ignore")
    # End on a whole line when there is one, so a rule is never half-cut.
    if "\n" in head:
        head = head[: head.rindex("\n")]
    head = head.rstrip()
    if not head:
        return None
    return f"{head}\n{_NOTES_CUT_LINE}"


def _apply_notes_budget(
    loaded: list[dict[str, str]], budget: int = PROJECT_NOTES_BUDGET_BYTES
) -> list[dict[str, str]]:
    """Keep notes within `budget` bytes in total; broader files are cut or dropped first.

    The returned list keeps the configured order; only who gets the budget
    follows specificity.
    """
    order = sorted(range(len(loaded)), key=lambda i: (_notes_rank(loaded[i]["path"]), i))
    left = budget
    kept: dict[int, dict[str, str]] = {}
    for i in order:
        item = loaded[i]
        size = len(item["content"].encode("utf-8"))
        if size <= left:
            kept[i] = item
            left -= size
            continue
        cut = _cut_to_bytes(item["content"], left)
        if cut is not None:
            kept[i] = {**item, "content": cut}
            left -= len(cut.encode("utf-8"))
        # A file that is cut or dropped uses the rest of the budget: broader
        # files after it would only fit in pieces, which reads worse than none.
        left = 0
    return [kept[i] for i in sorted(kept)]


def _parse_size_to_gib(value: str, unit: str) -> float | None:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None

    scale = {
        "B": 1 / _BYTES_PER_GIB,
        "KB": 1 / (1024 ** 2),
        "MB": 1 / 1024,
        "GB": 1,
        "TB": 1024,
    }.get((unit or "").upper())
    if scale is None:
        return None
    return round(amount * scale, 2)


def get_total_system_memory_gib() -> float | None:
    """Return detected physical system RAM in GiB."""
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return round(status.ullTotalPhys / _BYTES_PER_GIB, 1)
            return None

        page_size = os.sysconf("SC_PAGE_SIZE")
        phys_pages = os.sysconf("SC_PHYS_PAGES")
        return round((page_size * phys_pages) / _BYTES_PER_GIB, 1)
    except Exception:
        return None


def get_available_system_memory_gib() -> float | None:
    """Return currently available physical RAM in GiB."""
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return round(status.ullAvailPhys / _BYTES_PER_GIB, 1)
            return None

        page_size = os.sysconf("SC_PAGE_SIZE")
        avail_pages = os.sysconf("SC_AVPHYS_PAGES")
        return round((page_size * avail_pages) / _BYTES_PER_GIB, 1)
    except Exception:
        return None


def get_gpu_vram_gib() -> float | None:
    """Return total VRAM of the first NVIDIA GPU in GiB, or None if not found."""
    info = get_gpu_memory_info()
    return info.total_gib if info else None


def get_gpu_memory_info() -> GpuMemoryInfo | None:
    """Return live VRAM totals for the first NVIDIA GPU, or None if unavailable."""
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 0:
            return None
        lines = result.stdout.strip().splitlines()
        if not lines:
            return None
        first_line = lines[0].strip()
        if not first_line:
            return None
        parts = [part.strip() for part in first_line.split(",")]
        if len(parts) < 4:
            return None
        gpu_name, total_mib, used_mib, free_mib = parts[:4]
        return GpuMemoryInfo(
            gpu_name=gpu_name or None,
            total_gib=round(float(total_mib) / 1024, 1),
            used_gib=round(float(used_mib) / 1024, 1),
            free_gib=round(float(free_mib) / 1024, 1),
        )
    except Exception:
        return None


def get_cpu_usage_pct() -> float | None:
    """Return current total CPU usage percentage, or None if unavailable."""
    if psutil is None:
        return None
    try:
        return round(float(psutil.cpu_percent(interval=0.1)), 1)
    except Exception:
        return None


def _process_matches_local_ai(name: str, command: str) -> bool:
    lowered_name = (name or "").lower()
    lowered_command = (command or "").lower()
    return "ollama" in lowered_name or "ollama" in lowered_command


def _normalize_username(username: str | None) -> str:
    value = (username or "").strip().lower()
    if "\\" in value:
        value = value.split("\\")[-1]
    if "@" in value:
        value = value.split("@")[0]
    return value


def _current_username() -> str:
    return _normalize_username(getpass.getuser())


def _process_owner(proc) -> str:
    try:
        return str(proc.username() or "")
    except Exception:
        return ""


def _parse_nvidia_smi_process_table(output: str) -> list[tuple[int, str, float | None]]:
    processes: list[tuple[int, str, float | None]] = []
    for raw_line in output.splitlines():
        line = raw_line.rstrip()
        match = re.match(
            r"^\|\s*\d+\s+[^|]*?\s+(?P<pid>\d+)\s+(?P<kind>[A-Z+]+)\s+(?P<name>.+?)\s+(?P<memory>\d+|N/A)MiB\s*\|$",
            line,
        )
        if not match:
            continue
        memory_text = match.group("memory")
        gpu_memory_gib = None if memory_text == "N/A" else round(float(memory_text) / 1024, 2)
        processes.append((int(match.group("pid")), match.group("name").strip(), gpu_memory_gib))
    return processes


def list_user_gpu_processes() -> list[ProcessInfo]:
    """Return user-owned GPU processes reported by nvidia-smi."""
    if psutil is None:
        return []
    current_user = _current_username()
    current_pid = os.getpid()
    seen: dict[int, ProcessInfo] = {}

    def add_candidate(pid: int, name_hint: str = "", gpu_memory_gib: float | None = None) -> None:
        if pid == current_pid or pid in seen:
            return
        try:
            proc = psutil.Process(pid)
            owner = _process_owner(proc)
            if _normalize_username(owner) != current_user:
                return
            memory_info = proc.memory_info()
            command = " ".join(proc.cmdline()).strip()
            seen[pid] = ProcessInfo(
                pid=pid,
                name=(proc.name() or name_hint or f"pid-{pid}"),
                memory_gib=round(memory_info.rss / _BYTES_PER_GIB, 2) if memory_info else None,
                command=command,
                gpu_memory_gib=gpu_memory_gib,
                owner=owner,
                category="gpu",
            )
        except Exception:
            return

    try:
        result = subprocess.run(
            ["nvidia-smi"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return []
        for pid, name_hint, gpu_memory_gib in _parse_nvidia_smi_process_table(result.stdout):
            add_candidate(pid, name_hint=name_hint, gpu_memory_gib=gpu_memory_gib)
    except Exception:
        return []

    return sorted(seen.values(), key=lambda item: (item.name.lower(), item.pid))


def list_local_ai_processes() -> list[ProcessInfo]:
    """Return running Ollama/local AI processes that can be stopped to free resources."""
    if psutil is None:
        return []
    matches: list[ProcessInfo] = []
    current_pid = os.getpid()
    try:
        for proc in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
            info = proc.info
            pid = int(info.get("pid") or 0)
            if pid == current_pid:
                continue
            name = str(info.get("name") or "")
            cmdline = info.get("cmdline") or []
            command = " ".join(str(part) for part in cmdline).strip()
            if not _process_matches_local_ai(name, command):
                continue
            memory_info = info.get("memory_info")
            rss = getattr(memory_info, "rss", None)
            matches.append(
                ProcessInfo(
                    pid=pid,
                    name=name or f"pid-{pid}",
                    memory_gib=round(rss / _BYTES_PER_GIB, 2) if isinstance(rss, (int, float)) else None,
                    command=command,
                    owner=_process_owner(proc),
                    category="local-ai",
                )
            )
    except Exception:
        return []
    return sorted(matches, key=lambda item: (item.name.lower(), item.pid))


def list_reclaimable_processes() -> list[ProcessInfo]:
    """Return processes CodeMitra can stop to reclaim local CPU/GPU resources."""
    combined: dict[int, ProcessInfo] = {}
    for process in list_local_ai_processes():
        combined[process.pid] = process
    for process in list_user_gpu_processes():
        existing = combined.get(process.pid)
        if existing is None:
            combined[process.pid] = process
            continue
        combined[process.pid] = ProcessInfo(
            pid=existing.pid,
            name=existing.name,
            memory_gib=existing.memory_gib if existing.memory_gib is not None else process.memory_gib,
            cpu_pct=existing.cpu_pct if existing.cpu_pct is not None else process.cpu_pct,
            command=existing.command or process.command,
            gpu_memory_gib=process.gpu_memory_gib,
            owner=existing.owner or process.owner,
            category="local-ai+gpu",
        )
    return sorted(combined.values(), key=lambda item: (item.name.lower(), item.pid))




def get_model_placement(size_gib: float | None, vram_gib: float | None) -> str:
    """Classify a model's expected execution placement.

    Returns:
      "gpu"   — fits entirely in VRAM (fast, full GPU)
      "split" — partially offloaded (GPU + CPU, moderate speed)
      "cpu"   — too large for meaningful GPU use (slow, RAM only)
    """
    if size_gib is None or vram_gib is None:
        return "gpu"  # unknown — optimistic default
    gpu_threshold = vram_gib * 0.92   # fits with ~8 % overhead
    split_threshold = vram_gib * 1.75  # up to ~75 % overflow still worth splitting
    if size_gib <= gpu_threshold:
        return "gpu"
    if size_gib <= split_threshold:
        return "split"
    return "cpu"


def get_num_gpu_for_placement(placement: str, gpu_layers_cfg: str | int = "auto") -> int | None:
    """Return the num_gpu value to pass to Ollama based on placement and config.

    Returns None to let Ollama decide automatically (its default behaviour),
    0 to force CPU-only, or -1 to force all layers on GPU.
    """
    raw = str(gpu_layers_cfg).strip().lower()
    if raw != "auto":
        try:
            return int(raw)
        except ValueError:
            pass
    # auto mode: let Ollama decide for gpu/split; force CPU-only for cpu models
    if placement == "cpu":
        return 0
    return None  # Ollama picks the optimal layer split


def get_recommended_model_budget_gib() -> float | None:
    """Return the practical local-model size budget for this machine.

    GPU VRAM is preferred when available since inference runs on the GPU.
    Falls back to 50 % of system RAM when no GPU is detected.
    """
    vram_gib = get_gpu_vram_gib()
    if vram_gib is not None:
        # Leave ~8 % headroom for GPU overhead / OS
        return round(vram_gib * 0.92, 1)
    total_gib = get_total_system_memory_gib()
    if total_gib is None:
        return None
    return round(max(2.0, total_gib * 0.5), 1)


# CodeMitra is built and tested on qwen3.5 4B and 9B (D-015, D-029); the picker lists only the official qwen3.5 tags,
# not custom variants such as qwen3.5-32k (D-032, D-033).
SUPPORTED_FAMILIES = ("qwen35",)
SUPPORTED_BASE_NAMES = ("qwen3.5",)
# Other models allowed by name for the role trials (D-051): still need chat + native tool calling.
ALLOWED_BASE_NAMES = ("mimo-v2.6", "deepseek-r1")

# Context per model size, measured 2026-11-06 on the 8 GB GPU + 24 GB RAM machine (EVALS):
#   qwen3.5:4b 128K = 65% GPU, 24 tok/s (64K would be 100% GPU, 82 tok/s)  -- D-036: room over speed
#   qwen3.5 9B 128K = 47% GPU, 10 tok/s (never fits the GPU; 256K does not fit in RAM)  -- D-033
# With flash attention + q8_0 KV cache in Ollama (2026-11-07, D-039):
#   qwen3.5:4b 128K = 6.7 GB, 87% GPU, 27 tok/s;  qwen3.5 9B 256K (its maximum) = 12 GB, 43% GPU, 8 tok/s
SMALL_MODEL_CONTEXT = 131_072
LARGE_MODEL_CONTEXT = 262_144
LARGE_MODEL_PARAMETERS = 6_000_000_000


DEFAULT_MODELS = ("qwen3.5:4b", "qwen3.5:9b", "qwen3.5:latest")  # first installed one is used on a first start


def _codemitra_home() -> pathlib.Path:
    from app import migrate  # D-080: ~/.codemitra, or ~/.mitra until it has moved
    return migrate.resolve_home()


def load_last_model() -> str:
    try:
        return (_codemitra_home() / "last_model").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_last_model(name: str) -> None:
    try:
        home = _codemitra_home()
        home.mkdir(parents=True, exist_ok=True)
        (home / "last_model").write_text(name.strip() + "\n", encoding="utf-8")
    except OSError:
        pass


CONTEXT_CHOICES = {"32k": 32_768, "64k": 65_536, "128k": 131_072, "192k": 196_608, "256k": 262_144}


def _context_file() -> pathlib.Path:
    return _codemitra_home() / "context.json"


def load_context_choice(name: str) -> int:
    """The context the user picked for this model with /context (0 = none picked)."""
    try:
        return int(json.loads(_context_file().read_text(encoding="utf-8")).get(name.strip(), 0) or 0)
    except (OSError, ValueError, AttributeError):
        return 0


def save_context_choice(name: str, num_ctx: int) -> None:
    """Remember /context per model (0 removes the choice: back to the measured default)."""
    try:
        f = _context_file()
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        if num_ctx:
            data[name.strip()] = int(num_ctx)
        else:
            data.pop(name.strip(), None)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except (OSError, ValueError):
        pass


def parse_context_choice(text: str, max_ctx: int = 0) -> tuple[int, str]:
    """`/context <size>`: (num_ctx, "") or (0, error). "auto" gives (0, "") = back to the measured default."""
    word = text.strip().lower().replace(" ", "")
    if word == "auto":
        return 0, ""
    n = CONTEXT_CHOICES.get(word) or (int(word) if word.isdigit() else 0)
    if not n:
        return 0, f"Unknown size `{text.strip()}`. Use one of: {', '.join(CONTEXT_CHOICES)}, or auto."
    if n < MIN_CONTEXT:
        return 0, f"At least {MIN_CONTEXT // 1024}K: CodeMitra's prompt, code and tool results need room."
    if max_ctx and n > max_ctx:
        return 0, f"This model supports at most {max_ctx // 1024}K."
    return n, ""


def compact_threshold(cfg: dict, num_ctx: int) -> int:
    """Prompt size at which the chat compacts: 80% of the context, or lower if codemitra.toml caps it (E-046)."""
    cap = int(cfg.get("auto_compact_threshold") or 0)
    full = int(num_ctx * 0.8)
    return min(cap, full) if cap > 0 else full


def context_for_model(name: str) -> int:
    """num_ctx CodeMitra uses for a model when codemitra.toml does not set one: the /context choice, else measured."""
    facts = get_model_facts(name) or {}
    native = int(facts.get("context") or 0)  # e.g. deepseek-r1:8b supports 128K: never ask for more
    chosen = load_context_choice(name)
    if chosen:
        return min(chosen, native) if native else chosen
    params = facts.get("parameters") or 0
    measured = LARGE_MODEL_CONTEXT if params >= LARGE_MODEL_PARAMETERS else SMALL_MODEL_CONTEXT
    return min(measured, native) if native else measured
MIN_PARAMETERS = 4_000_000_000   # qwen3.5:2b and smaller cannot drive a coding agent
MIN_CONTEXT = 32_768             # CodeMitra's prompt + code + tool results need room
_facts_cache: dict[str, dict | None] = {}


def _ollama_base_url() -> str:
    host = (os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434").strip()
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    return host.rstrip("/")


def get_model_facts(name: str) -> dict | None:
    """What Ollama reports for a model: capabilities, parameter count, context length. None if unknown."""
    if name in _facts_cache:
        return _facts_cache[name]
    facts: dict | None = None
    try:
        import json as _json
        import urllib.request

        req = urllib.request.Request(
            f"{_ollama_base_url()}/api/show",
            data=_json.dumps({"model": name}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = _json.loads(resp.read().decode("utf-8"))
        info = data.get("model_info") or {}
        context = next((v for k, v in info.items() if k.endswith(".context_length") and isinstance(v, int)), None)
        params = info.get("general.parameter_count")
        facts = {
            "family": str((data.get("details") or {}).get("family") or "") or None,
            "capabilities": tuple(str(c) for c in data.get("capabilities") or ()),
            "parameters": params if isinstance(params, int) else None,
            "context": context,
        }
    except Exception:
        facts = None
    _facts_cache[name] = facts
    return facts




def compatibility_problem(facts: dict | None, name: str | None = None) -> str | None:
    """Why a model cannot run CodeMitra, or None if it can (unknown facts get the benefit of the doubt)."""
    if not facts:
        return None
    caps = facts.get("capabilities") or ()
    if "completion" not in caps:
        return "not a chat model"
    if "tools" not in caps:
        return "no tool calling"
    allowed = bool(name) and name.split(":", 1)[0] in ALLOWED_BASE_NAMES
    if not allowed and facts.get("family") and facts["family"] not in SUPPORTED_FAMILIES:
        return f"not qwen3.5 (family {facts['family']})"
    if not allowed and name and name.split(":", 1)[0] not in SUPPORTED_BASE_NAMES:
        return "custom qwen3.5 variant (CodeMitra sets the context itself)"
    if facts.get("parameters") and facts["parameters"] < MIN_PARAMETERS:
        return f"too small ({facts['parameters'] / 1e9:.1f}B parameters)"
    if facts.get("context") and facts["context"] < MIN_CONTEXT:
        return f"context too short ({facts['context'] // 1024}K)"
    return None


def is_compatible_model(facts: dict | None, name: str | None = None) -> bool:
    return compatibility_problem(facts, name) is None


def _local_tag_rows() -> list[tuple[str, str, str]] | None:
    """The local models from Ollama's /api/tags, as `ollama list` rows; None when it does not answer.
    E-241: three `ollama list` subprocesses ran before the banner; on Windows a timed-out child that left a pipe
    open can block the start (the blank screen of 2026-12-10). One HTTP call has a real timeout."""
    from app import remote
    models, error = remote.probe(_ollama_base_url(), timeout=5)
    return None if error else remote.tag_rows(models)


def get_local_model_inventory(*, include_incompatible: bool = False) -> list[LocalModelInfo]:
    """Return local Ollama models with parsed sizes and hardware guidance.

    Only models CodeMitra can run (chat + native tool calling) are returned unless include_incompatible is True;
    embedding, OCR and other models that cannot call tools are left out.
    """
    try:
        from app import remote
        on_remote = remote.active()
        if on_remote:  # `ollama list` would drop the token path of the remote URL: ask its API (D-060)
            models_json, _ = remote.probe(on_remote["url"], timeout=15)
            rows = remote.tag_rows(models_json)
        else:
            rows = _local_tag_rows()
        if rows is None:  # Ollama's API did not answer: ask the CLI (it says what is wrong, quickly)
            result = subprocess.run(
                ["ollama", "list"],
                capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL,
            )
            rows = []
            for line in result.stdout.strip().splitlines()[1:]:  # skip header
                parts = line.split()
                if len(parts) >= 4:
                    rows.append((parts[0], parts[2], parts[3]))
        vram_gib = get_gpu_vram_gib()
        models: list[LocalModelInfo] = []
        for name, size_value, size_unit in rows:
            if size_value == "-" or size_unit == "-":
                continue
            size_text = f"{size_value} {size_unit}"
            size_gib = _parse_size_to_gib(size_value, size_unit)
            placement = get_model_placement(size_gib, vram_gib)
            # Recommended = fits in GPU or is worth splitting (not pure CPU)
            recommended = placement in ("gpu", "split")
            facts = get_model_facts(name)
            caps = facts["capabilities"] if facts else None
            compatible = is_compatible_model(facts, name)
            if not compatible and not include_incompatible:
                continue
            context = 0
            if compatible and facts:
                large = (facts.get("parameters") or 0) >= LARGE_MODEL_PARAMETERS
                context = LARGE_MODEL_CONTEXT if large else SMALL_MODEL_CONTEXT
                if facts.get("context"):
                    context = min(context, int(facts["context"]))  # never more than the model supports
                if context > 65_536 and placement == "gpu":
                    placement = "split"  # measured: above 64K the 4B and the 9B spill to CPU (D-033, D-036)
            if on_remote:  # the local GPU says nothing about the remote one
                placement, recommended = "remote", True
            models.append(
                LocalModelInfo(
                    name=name,
                    size_text=size_text,
                    size_gib=size_gib,
                    recommended=recommended,
                    placement=placement,
                    capabilities=caps or (),
                    compatible=compatible,
                    context=context,
                )
            )
        return models
    except Exception:
        return []






def remove_local_model(model_name: str) -> tuple[bool, str]:
    """Remove a local Ollama model by name."""
    target = (model_name or "").strip()
    if not target:
        return False, "No model name provided."

    try:
        result = subprocess.run(
            ["ollama", "rm", target],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception as exc:
        return False, f"Could not run `ollama rm`: {exc}"

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or f"Failed to remove `{target}`."
        return False, detail

    detail = (result.stdout or "").strip() or f"Removed `{target}`."
    return True, detail


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base, returning new dict."""
    result = dict(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _load_config_layer(path: pathlib.Path) -> dict:
    """Load a single TOML config layer if it exists."""
    if path.exists():
        try:
            with open(path, "rb") as f:
                return tomllib.load(f)
        except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
            # audit 2026-12-10: one bad file crashed every command; say which file and why, and go on without it
            print(f"codemitra: {path} could not be read ({exc}); ignored until it is fixed", file=sys.stderr)
    return {}


def detect_project_root(start: str | os.PathLike | None = None) -> pathlib.Path:
    """Find the nearest parent directory that looks like a project root."""
    raw_start = pathlib.Path(start).resolve() if start else pathlib.Path.cwd().resolve()
    current = raw_start if raw_start.is_dir() else raw_start.parent

    for candidate in (current, *current.parents):
        if any((candidate / marker).exists() for marker in _PROJECT_ROOT_MARKERS):
            return candidate
    return current


def get_config_paths(workspace: str | os.PathLike | None = None) -> dict[str, pathlib.Path]:
    """Return the layered config paths for the resolved workspace."""
    root = detect_project_root(workspace)
    return {
        "user": _USER_CONFIG_FILE,
        "project": root / _TOML_NAME,
        "local": root / ".codemitra" / _LOCAL_TOML_NAME,
        "rules": root / _RULES_NAME,
    }


def load(cwd: str | None = None, cli_overrides: dict | None = None) -> dict:
    """
    Load layered configuration with precedence:
    1. User defaults (~/.config/codemitra/codemitra.toml)
    2. Project settings (codemitra.toml in workspace)
    3. Local overrides (.codemitra/local.toml, gitignored)
    4. CLI/session overrides (passed via cli_overrides dict)
    5. Environment variables (.env, OLLAMA_API_KEY)
    """
    root = detect_project_root(cwd)
    cfg = dict(_DEFAULTS)

    # Layer 1: User defaults
    user_cfg = _load_config_layer(_USER_CONFIG_FILE)
    cfg = _deep_merge(cfg, user_cfg)

    # Layer 2: Project settings
    project_cfg = _load_config_layer(root / _TOML_NAME)
    cfg = _deep_merge(cfg, project_cfg)

    # Layer 3: Local overrides (gitignored)
    local_cfg = _load_config_layer(root / ".codemitra" / _LOCAL_TOML_NAME)
    cfg = _deep_merge(cfg, local_cfg)

    # Layer 4: CLI/session overrides
    if cli_overrides:
        cfg = _deep_merge(cfg, cli_overrides)

    # Layer 5: Environment variables
    dotenv_vars = _load_dotenv(root / ".env")
    cfg["ollama_api_key"] = (
        os.getenv("OLLAMA_API_KEY")
        or dotenv_vars.get("OLLAMA_API_KEY")
        or cfg.get("ollama_api_key", "")
    )

    # Post-processing
    rules_path = root / _RULES_NAME
    cfg["rules"] = rules_path.read_text(encoding="utf-8") if rules_path.exists() else None
    cfg["project_instructions"] = _load_project_instructions(root, cfg.get("instruction_files"))
    cfg["workspace"] = str(root)
    raw_roots = cfg.get("allowed_roots") or []
    if isinstance(raw_roots, str):
        raw_roots = [raw_roots]
    cfg["allowed_roots"] = [
        str((root / entry).resolve()) if not pathlib.Path(entry).is_absolute() else str(pathlib.Path(entry).resolve())
        for entry in raw_roots
    ]
    raw_disabled_tools = cfg.get("disabled_tools") or []
    cfg["disabled_tools"] = list(raw_disabled_tools) if isinstance(raw_disabled_tools, list) else [str(raw_disabled_tools)]
    raw_disabled_commands = cfg.get("disabled_commands") or []
    cfg["disabled_commands"] = list(raw_disabled_commands) if isinstance(raw_disabled_commands, list) else [str(raw_disabled_commands)]
    raw_skill_dirs = cfg.get("skill_dirs") or []
    if isinstance(raw_skill_dirs, str):
        raw_skill_dirs = [raw_skill_dirs]
    cfg["skill_dirs"] = list(raw_skill_dirs)
    raw_playbook_dirs = cfg.get("playbook_dirs") or []
    if isinstance(raw_playbook_dirs, str):
        raw_playbook_dirs = [raw_playbook_dirs]
    cfg["playbook_dirs"] = list(raw_playbook_dirs)
    raw_plugin_dirs = cfg.get("plugin_dirs") or []
    if isinstance(raw_plugin_dirs, str):
        raw_plugin_dirs = [raw_plugin_dirs]
    cfg["plugin_dirs"] = list(raw_plugin_dirs)

    from app import remote  # a remote Ollama (Kaggle) wins over the local one while it is set (D-060)
    return remote.apply(cfg)




