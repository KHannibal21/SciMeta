#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta API Client — Production v5.0
====================================

Backend v5 endpoint-терімен толық үйлесімді CLI.

ТҮЗЕТІЛГЕН МӘСЕЛЕЛЕР:
    ✅ /train енді 202 + job_id → --wait арқылы /train/status polling
    ✅ Retry ТЕК идемпотентті әдістерде (POST/PATCH қайталанбайды)
    ✅ 409 DUPLICATE анықталады, --replace арқылы жаңарту
    ✅ batch-upload: skip/replace/resume, бір қатеде тоқтамайды
    ✅ error_code көрсетіледі, 422 кестесі
    ✅ --json машиналық режим (логтар stderr-ге)
    ✅ Жаңа командалар: raw, count, feedback-list, cache-*, ml-reload,
       health-detailed, train-status
    ✅ Типтік қорғаныс (dict емес жауап, None өрістер)

Қолдану:
    python scripts/sample_client.py diagnose
    python scripts/sample_client.py upload paper.pdf --replace
    python scripts/sample_client.py batch-upload ./papers --replace
    python scripts/sample_client.py train --epochs 4 --wait
    python scripts/sample_client.py train-status <job_id>
    python scripts/sample_client.py list --limit 10 --json
    python scripts/sample_client.py export 1 -f ris -o paper.ris

Автор: SciMeta Team
Нұсқа: 5.0.0
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import shlex
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ============================================================================
# OPTIONAL DEPENDENCIES
# ============================================================================
try:
    from rich.console import Console
    from rich.syntax import Syntax
    from rich.table import Table
    RICH_AVAILABLE = True
    console = Console()
except ImportError:
    RICH_AVAILABLE = False
    console = None

try:
    from tqdm import tqdm
    TQDM_AVAILABLE = True
except ImportError:
    tqdm = None
    TQDM_AVAILABLE = False

# ============================================================================
# CONFIG
# ============================================================================
DEFAULT_API_URL = os.getenv("SCIMETA_API_URL", "http://localhost:8000")
CONNECT_TIMEOUT = 10
READ_TIMEOUT = int(os.getenv("SCIMETA_TIMEOUT", "300"))
MAX_RETRIES = 3
RETRY_BACKOFF = 0.5
RETRY_JITTER_MAX = 1.0
POOL_CONNECTIONS = 10
POOL_MAXSIZE = 20

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt", ".text", ".md", ".rst"}
EXPORT_FORMATS = ["json", "xml", "bibtex", "bib", "dublin", "dublin_core", "dc", "ris"]

# Идемпотентті әдістер ғана қайталанады
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE", "TRACE"})

QUIET = False
JSON_MODE = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stderr,
)
logger = logging.getLogger("scimeta_client")


class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    GRAY = "\033[90m"


# ============================================================================
# OUTPUT
# ============================================================================
def _use_rich() -> bool:
    return RICH_AVAILABLE and console is not None and not JSON_MODE


def print_success(message: str) -> None:
    if QUIET or JSON_MODE:
        return
    if _use_rich():
        console.print(f"[bold green]✅ {message}[/bold green]")
    else:
        print(f"{Colors.GREEN}✅ {message}{Colors.RESET}")


def print_error(message: str) -> None:
    if JSON_MODE:
        return
    if _use_rich():
        console.print(f"[bold red]❌ {message}[/bold red]")
    else:
        print(f"{Colors.RED}❌ {message}{Colors.RESET}", file=sys.stderr)


def print_warning(message: str) -> None:
    if QUIET or JSON_MODE:
        return
    if _use_rich():
        console.print(f"[bold yellow]⚠️  {message}[/bold yellow]")
    else:
        print(f"{Colors.YELLOW}⚠️  {message}{Colors.RESET}")


def print_info(message: str) -> None:
    if QUIET or JSON_MODE:
        return
    if _use_rich():
        console.print(f"[blue]ℹ️  {message}[/blue]")
    else:
        print(f"{Colors.BLUE}ℹ️  {message}{Colors.RESET}")


def emit(data: Any) -> None:
    """--json режимінде нәтижені stdout-қа шығару."""
    if JSON_MODE:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def print_json(data: Any, title: Optional[str] = None) -> None:
    if JSON_MODE:
        emit(data)
        return
    if QUIET:
        return
    text = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    if _use_rich():
        if title:
            console.print(f"[bold]{title}[/bold]")
        console.print(Syntax(text, "json", theme="monokai"))
    else:
        if title:
            print(f"\n{Colors.BOLD}{title}{Colors.RESET}")
        print(text)


def print_table(headers: Sequence[str], rows: Sequence[Sequence[Any]],
                title: Optional[str] = None) -> None:
    if JSON_MODE:
        emit([dict(zip(headers, row)) for row in rows])
        return
    if QUIET:
        return
    if _use_rich():
        table = Table(title=title, show_header=True, header_style="bold cyan")
        for header in headers:
            table.add_column(str(header))
        for row in rows:
            table.add_row(*[str(cell) for cell in row])
        console.print(table)
        return
    if title:
        print(f"\n{Colors.BOLD}{title}{Colors.RESET}")
    widths = [len(str(h)) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            if i < len(widths):
                widths[i] = max(widths[i], len(str(cell)))
    line = " | ".join(str(h).ljust(widths[i]) for i, h in enumerate(headers))
    print(line)
    print("-" * len(line))
    for row in rows:
        print(" | ".join(str(c).ljust(widths[i]) for i, c in enumerate(row)))


def print_api_error(result: Dict[str, Any], context: str = "Operation") -> None:
    error = result.get("error")
    status = result.get("status", "N/A")
    code = result.get("error_code")
    suffix = f" [{code}]" if code else ""
    if isinstance(error, dict) and "_formatted_422" in error:
        print_error(f"{context} — validation error (HTTP 422){suffix}")
        print_table(["Field", "Error"], error["_formatted_422"], title="Validation details")
    else:
        print_error(f"{context} (HTTP {status}){suffix}: {error}")


def _text(value: Any, default: str = "N/A", limit: int = 0) -> str:
    if value is None:
        return default
    s = str(value)
    if limit and len(s) > limit:
        s = s[:limit] + "…"
    return s


def _join(value: Any, count: int = 0, sep: str = ", ") -> str:
    if not isinstance(value, (list, tuple)):
        return _text(value)
    items = [str(v) for v in value if v]
    if count:
        items = items[:count]
    return sep.join(items) if items else "N/A"


# ============================================================================
# RETRY (идемпотентті ғана)
# ============================================================================
class JitterRetry(Retry):
    def __init__(self, *args: Any, jitter_max: float = 1.0, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.jitter_max = jitter_max

    def get_backoff_time(self) -> float:
        base = super().get_backoff_time()
        if base and base > 0:
            return base + random.uniform(0, self.jitter_max)
        return base or 0.0

    def new(self, **kw: Any) -> "JitterRetry":
        kw.setdefault("jitter_max", self.jitter_max)
        return super().new(**kw)  # type: ignore[return-value]


# ============================================================================
# PROGRESS WRAPPER
# ============================================================================
class ProgressFileWrapper:
    """requests-ке ұзындықты бір рет береді, оқу кезінде seek жасамайды."""

    def __init__(self, file_obj: Any, total: int,
                 callback: Optional[Callable[[int], None]] = None) -> None:
        self._fh = file_obj
        self._total = total
        self._callback = callback

    def read(self, size: int = -1) -> bytes:
        data = self._fh.read(size)
        if data and self._callback:
            self._callback(len(data))
        return data

    def __len__(self) -> int:
        return self._total

    def __getattr__(self, name: str) -> Any:
        return getattr(self._fh, name)


def get_mime_type(filename: str) -> str:
    return {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".doc": "application/msword",
        ".txt": "text/plain",
        ".text": "text/plain",
        ".md": "text/markdown",
        ".rst": "text/x-rst",
    }.get(Path(filename).suffix.lower(), "application/octet-stream")


# ============================================================================
# HTTP CLIENT
# ============================================================================
@dataclass
class APIClient:
    base_url: str
    timeout: int = READ_TIMEOUT
    max_retries: int = MAX_RETRIES
    _session: Optional[requests.Session] = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")
        self._session = self._build_session()

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        retry = JitterRetry(
            total=self.max_retries,
            connect=self.max_retries,
            read=self.max_retries,
            status=self.max_retries,
            backoff_factor=RETRY_BACKOFF,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=IDEMPOTENT_METHODS,
            raise_on_status=False,
            respect_retry_after_header=True,
            jitter_max=RETRY_JITTER_MAX,
        )
        adapter = HTTPAdapter(
            max_retries=retry,
            pool_connections=POOL_CONNECTIONS,
            pool_maxsize=POOL_MAXSIZE,
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.headers.update({
            "Accept": "application/json",
            "X-Client": "SciMeta-CLI/5.0",
        })
        return session

    @property
    def _timeout_tuple(self) -> Tuple[int, int]:
        return (CONNECT_TIMEOUT, self.timeout)

    def _normalize(self, response: requests.Response) -> Dict[str, Any]:
        ctype = response.headers.get("Content-Type", "").lower()
        is_json = "application/json" in ctype
        payload: Any = None
        if is_json:
            try:
                payload = response.json()
            except (json.JSONDecodeError, ValueError):
                payload = response.text
        else:
            payload = response.text

        if response.status_code in (200, 201, 202, 204):
            return {"success": True, "data": payload, "status": response.status_code}

        error_code: Optional[str] = None
        detail: Any = payload
        if isinstance(payload, dict):
            error_code = payload.get("error_code")
            detail = payload.get("detail", payload)

        if response.status_code == 422 and isinstance(detail, list) and all(
            isinstance(d, dict) for d in detail
        ):
            rows = [
                [" -> ".join(str(x) for x in d.get("loc", [])) or "—", d.get("msg", "")]
                for d in detail
            ]
            return {
                "success": False,
                "error": {"_formatted_422": rows, "raw": detail},
                "status": 422,
                "error_code": error_code or "VALIDATION_ERROR",
            }

        return {
            "success": False,
            "error": detail,
            "status": response.status_code,
            "error_code": error_code,
        }

    def _request(self, method: str, endpoint: str, **kwargs: Any) -> Dict[str, Any]:
        if self._session is None:
            return {"success": False, "error": "session not initialized", "status": 0}
        kwargs.setdefault("timeout", self._timeout_tuple)
        try:
            response = self._session.request(method, f"{self.base_url}{endpoint}", **kwargs)
            return self._normalize(response)
        except requests.exceptions.Timeout:
            return {"success": False, "error": f"timeout ({self.timeout}s)", "status": 0}
        except requests.exceptions.ConnectionError as exc:
            return {"success": False, "error": f"cannot connect to {self.base_url}: {exc}", "status": 0}
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "error": str(exc), "status": 0}

    def get(self, endpoint: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        return self._request("GET", endpoint, params=params)

    def post(self, endpoint: str, data: Optional[Dict] = None,
             files: Optional[Dict] = None, params: Optional[Dict] = None) -> Dict[str, Any]:
        return self._request("POST", endpoint, json=data, files=files, params=params)

    def patch(self, endpoint: str, data: Dict) -> Dict[str, Any]:
        return self._request("PATCH", endpoint, json=data)

    def delete(self, endpoint: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        return self._request("DELETE", endpoint, params=params)

    def close(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
            except Exception as exc:  # noqa: BLE001
                logger.debug("session close: %s", exc)
            self._session = None


def _dict_or_empty(result: Dict[str, Any]) -> Dict[str, Any]:
    data = result.get("data")
    return data if isinstance(data, dict) else {}


def _list_or_empty(result: Dict[str, Any]) -> List[Any]:
    data = result.get("data")
    return data if isinstance(data, list) else []


# ============================================================================
# COMMANDS: диагностика
# ============================================================================
def cmd_health(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get("/health")
    if not result["success"]:
        print_api_error(result, "Health check")
        return 1
    data = _dict_or_empty(result)
    print_success(f"API {data.get('status', '?')} (v{data.get('version', '?')})")
    models = data.get("models") or {}
    rows = [[name, "loaded" if ok else "not loaded"] for name, ok in models.items()]
    print_table(["Model", "Status"], rows, title="ML Models")
    emit(data) if JSON_MODE else None
    return 0 if data.get("status") in ("ok", "degraded") else 1


def cmd_health_detailed(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get("/health/detailed")
    if not result["success"]:
        print_api_error(result, "Detailed health")
        return 1
    print_json(result["data"], title="Detailed Health")
    return 0


def cmd_diagnose(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Диагностика (5 қадам)")
    ok = True

    print_info("[1/5] Соединение...")
    started = time.perf_counter()
    result = client.get("/health")
    latency = (time.perf_counter() - started) * 1000
    if result["success"]:
        print_success(f"OK ({latency:.0f} мс)")
    else:
        print_api_error(result, "Connection")
        return 1

    print_info("[2/5] /health...")
    data = _dict_or_empty(result)
    print_success(f"status={data.get('status')} version={data.get('version')}")
    if data.get("status") != "ok":
        print_warning("API degraded — кейбір модельдер жүктелмеген")
        ok = False

    print_info("[3/5] /publications...")
    res = client.get("/publications", params={"limit": 1})
    if res["success"]:
        print_success(f"OK, {len(_list_or_empty(res))} жол")
    else:
        print_api_error(res, "Publications")
        ok = False

    print_info("[4/5] /statistics...")
    res = client.get("/statistics")
    if res["success"]:
        print_success("OK")
    else:
        print_api_error(res, "Statistics")
        ok = False

    print_info("[5/5] /ml/status...")
    res = client.get("/ml/status")
    if res["success"]:
        ml = _dict_or_empty(res)
        print_success(f"device={ml.get('device')}")
        for name in ("bert_classifier", "embedder", "fallback_tfidf", "keybert", "spacy"):
            block = ml.get(name) or {}
            state = "loaded" if block.get("loaded") else "not loaded"
            print_info(f"  {name}: {state}")
    else:
        print_api_error(res, "ML status")
        ok = False

    print_success("Диагностика аяқталды") if ok else print_warning("Диагностика: проблемалар бар")
    return 0 if ok else 1


def cmd_ml_status(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get("/ml/status")
    if not result["success"]:
        print_api_error(result, "ML status")
        return 1
    print_json(result["data"], title="ML Status")
    return 0


def cmd_ml_reload(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Модельдерді қайта жүктеу...")
    result = client.post("/ml/reload")
    if not result["success"]:
        print_api_error(result, "ML reload")
        return 1
    data = _dict_or_empty(result)
    print_success(data.get("message", "Reloaded"))
    print_info(f"bert_loaded={data.get('bert_loaded')} embedder={data.get('embedder')}")
    emit(data) if JSON_MODE else None
    return 0


def cmd_cache_stats(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get("/cache/stats")
    if not result["success"]:
        print_api_error(result, "Cache stats")
        return 1
    print_json(result["data"], title="Analysis Cache")
    return 0


def cmd_cache_clear(client: APIClient, args: argparse.Namespace) -> int:
    result = client.post("/cache/clear")
    if not result["success"]:
        print_api_error(result, "Cache clear")
        return 1
    print_success("Кэш тазартылды")
    emit(result["data"]) if JSON_MODE else None
    return 0


# ============================================================================
# COMMANDS: upload
# ============================================================================
def _upload_one(client: APIClient, path: Path, replace: bool,
                show_progress: bool) -> Dict[str, Any]:
    size = path.stat().st_size
    mime = get_mime_type(path.name)
    params = {"replace": "true"} if replace else None
    with open(path, "rb") as handle:
        if show_progress and TQDM_AVAILABLE and size > 1024 * 1024 and not JSON_MODE and not QUIET:
            with tqdm(total=size, unit="B", unit_scale=True,
                      desc=f"Upload {path.name[:24]}") as bar:
                wrapped = ProgressFileWrapper(handle, size, bar.update)
                files = {"file": (path.name, wrapped, mime)}
                return client.post("/upload", files=files, params=params)
        files = {"file": (path.name, handle, mime)}
        return client.post("/upload", files=files, params=params)


def cmd_upload(client: APIClient, args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print_error(f"File not found: {path}")
        return 1
    print_info(f"Uploading {path.name} ({path.stat().st_size / 1024:.1f} KB)")
    result = _upload_one(client, path, args.replace, show_progress=True)

    if not result["success"]:
        if result.get("status") == 409:
            print_error("Файл бұрыннан бар. --replace қолданыңыз.")
        print_api_error(result, "Upload")
        return 1

    data = _dict_or_empty(result)
    metadata = data.get("metadata") or {}
    classification = metadata.get("classification") or {}
    print_success(f"Uploaded, ID={data.get('id')}")
    rows = [
        ["Title", _text(metadata.get("title"), limit=70)],
        ["Authors", _join(metadata.get("authors"), 3)],
        ["Year", _text(metadata.get("year"))],
        ["Language", _text(metadata.get("language"))],
        ["Category", _text(classification.get("label"))],
        ["Confidence", f"{(classification.get('confidence') or 0):.2%}"],
        ["Model", _text(classification.get("model_used"))],
        ["Keywords", _join(metadata.get("keywords"), 6)],
        ["References", _text(metadata.get("num_references"), "0")],
        ["DOI", _text(metadata.get("doi"))],
    ]
    print_table(["Field", "Value"], rows, title="Extracted Metadata")

    if args.verbose:
        print_json(data, title="Full Response")
    if args.save:
        Path(args.save).write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print_info(f"Saved → {args.save}")
    emit(data) if JSON_MODE else None
    return 0


def cmd_batch_upload(client: APIClient, args: argparse.Namespace) -> int:
    directory = Path(args.directory)
    if not directory.is_dir():
        print_error(f"Not a directory: {directory}")
        return 1
    files = sorted(
        f for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not files:
        print_warning("Қолдау көрсетілетін файлдар жоқ")
        return 0

    print_info(f"{len(files)} файл табылды")
    results: List[Dict[str, Any]] = []
    counters = {"success": 0, "skipped": 0, "failed": 0}

    for index, path in enumerate(files, 1):
        print_info(f"[{index}/{len(files)}] {path.name}")
        result = _upload_one(client, path, args.replace, show_progress=False)
        if result["success"]:
            data = _dict_or_empty(result)
            title = _text((data.get("metadata") or {}).get("title"), limit=50)
            print_success(f"  ID={data.get('id')} {title}")
            results.append({"file": path.name, "id": data.get("id"), "status": "success"})
            counters["success"] += 1
        elif result.get("status") == 409:
            print_warning("  бұрыннан бар — өткізілді")
            results.append({"file": path.name, "status": "skipped", "reason": "duplicate"})
            counters["skipped"] += 1
        else:
            print_error(f"  қате: {result.get('error')}")
            results.append({
                "file": path.name, "status": "failed",
                "error": str(result.get("error")), "code": result.get("error_code"),
            })
            counters["failed"] += 1
            if not args.continue_on_error:
                print_error("--continue-on-error жоқ, тоқтатылды")
                break

    print_table(
        ["Result", "Count"],
        [["success", counters["success"]], ["skipped", counters["skipped"]],
         ["failed", counters["failed"]]],
        title="Batch Summary",
    )
    if args.save:
        Path(args.save).write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print_info(f"Report → {args.save}")
    emit({"counters": counters, "results": results}) if JSON_MODE else None
    return 0 if counters["failed"] == 0 else 1


# ============================================================================
# COMMANDS: metadata
# ============================================================================
def cmd_get(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get(f"/metadata/{args.id}")
    if not result["success"]:
        print_api_error(result, f"Get #{args.id}")
        return 1
    print_json(result["data"], title=f"Publication #{args.id}")
    return 0


def cmd_raw(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get(f"/metadata/{args.id}/raw")
    if not result["success"]:
        print_api_error(result, f"Raw #{args.id}")
        return 1
    text = result["data"] if isinstance(result["data"], str) else str(result["data"])
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print_success(f"Raw text → {args.output} ({len(text)} chars)")
    elif JSON_MODE:
        emit({"id": args.id, "length": len(text), "text": text})
    else:
        print(text if args.full else text[:4000])
        if not args.full and len(text) > 4000:
            print_info(f"... {len(text) - 4000} таңба қалды (--full)")
    return 0


def cmd_list(client: APIClient, args: argparse.Namespace) -> int:
    params: Dict[str, Any] = {"offset": args.offset, "limit": args.limit}
    if args.query:
        params["q"] = args.query
    if args.include_deleted:
        params["include_deleted"] = "true"
    result = client.get("/publications", params=params)
    if not result["success"]:
        print_api_error(result, "List")
        return 1
    publications = _list_or_empty(result)
    if not publications:
        print_warning("Жазбалар жоқ")
        emit([]) if JSON_MODE else None
        return 0
    rows = []
    for pub in publications:
        if not isinstance(pub, dict):
            continue
        metadata = pub.get("metadata") or {}
        classification = metadata.get("classification") or {}
        rows.append([
            _text(pub.get("id")),
            _text(metadata.get("title") or pub.get("title"), limit=42),
            _join(metadata.get("authors"), 2),
            _text(metadata.get("year")),
            _text(classification.get("label")),
            _text(pub.get("createdAt"), "")[:10],
            "yes" if pub.get("deleted") else "",
        ])
    print_table(["ID", "Title", "Authors", "Year", "Category", "Created", "Del"],
                rows, title=f"Publications ({len(rows)})")
    emit(publications) if JSON_MODE else None
    return 0


def cmd_count(client: APIClient, args: argparse.Namespace) -> int:
    params = {"include_deleted": "true"} if args.include_deleted else None
    result = client.get("/publications/count", params=params)
    if not result["success"]:
        print_api_error(result, "Count")
        return 1
    data = _dict_or_empty(result)
    print_success(f"Count: {data.get('count', 0)}")
    emit(data) if JSON_MODE else None
    return 0


def cmd_search(client: APIClient, args: argparse.Namespace) -> int:
    payload = {"query": args.query, "limit": args.limit}
    if args.threshold is not None:
        payload["threshold"] = args.threshold
    result = client.post("/search", data=payload)
    if not result["success"]:
        print_api_error(result, "Semantic search")
        return 1
    data = _dict_or_empty(result)
    items = data.get("results") or []
    if not items:
        print_warning("Нәтиже жоқ")
        emit(data) if JSON_MODE else None
        return 0
    rows = [
        [_text(r.get("serverId")), _text(r.get("title"), limit=52),
         f"{(r.get('similarity') or 0):.3f}"]
        for r in items if isinstance(r, dict)
    ]
    print_table(["ID", "Title", "Similarity"], rows, title=f"Semantic ({len(rows)})")
    emit(data) if JSON_MODE else None
    return 0


def cmd_text_search(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get("/search", params={"q": args.query, "limit": args.limit})
    if not result["success"]:
        print_api_error(result, "Text search")
        return 1
    items = _list_or_empty(result)
    if not items:
        print_warning("Нәтиже жоқ")
        emit([]) if JSON_MODE else None
        return 0
    rows = []
    for pub in items:
        if not isinstance(pub, dict):
            continue
        metadata = pub.get("metadata") or {}
        rows.append([
            _text(pub.get("id")),
            _text(metadata.get("title") or pub.get("title"), limit=50),
            _join(metadata.get("authors"), 2),
            _text(metadata.get("year")),
        ])
    print_table(["ID", "Title", "Authors", "Year"], rows, title=f"Text search ({len(rows)})")
    emit(items) if JSON_MODE else None
    return 0


def cmd_reanalyze(client: APIClient, args: argparse.Namespace) -> int:
    print_info(f"Reanalyzing #{args.id}...")
    result = client.post(f"/reanalyze/{args.id}")
    if not result["success"]:
        print_api_error(result, "Reanalyze")
        return 1
    print_success("Reanalysis complete")
    print_json(result["data"], title="New Metadata")
    return 0


def cmd_export(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get(
        f"/metadata/{args.id}/export",
        params={"format": args.format, "download": "true" if args.output else "false"},
    )
    if not result["success"]:
        print_api_error(result, "Export")
        return 1
    data = result["data"]
    if args.output:
        path = Path(args.output)
        if isinstance(data, (dict, list)):
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        else:
            path.write_text(str(data), encoding="utf-8")
        print_success(f"Exported → {path}")
    elif args.format == "json":
        print_json(data, title=f"#{args.id} ({args.format})")
    elif JSON_MODE:
        emit({"id": args.id, "format": args.format, "content": data})
    else:
        print(data)
    return 0


def cmd_delete(client: APIClient, args: argparse.Namespace) -> int:
    if not args.yes:
        mode = "hard" if args.hard else "soft"
        answer = input(f"Delete #{args.id} ({mode})? [y/N]: ").strip().lower()
        if answer != "y":
            print_info("Cancelled")
            return 0
    result = client.delete(f"/metadata/{args.id}", params={"hard": str(args.hard).lower()})
    if not result["success"]:
        print_api_error(result, "Delete")
        return 1
    print_success(f"#{args.id} deleted")
    emit(result["data"]) if JSON_MODE else None
    return 0


# ============================================================================
# COMMANDS: feedback / training
# ============================================================================
def cmd_feedback(client: APIClient, args: argparse.Namespace) -> int:
    result = client.post("/feedback", data={
        "publication_id": args.id, "corrected_label": args.label,
    })
    if not result["success"]:
        print_api_error(result, "Feedback")
        return 1
    data = _dict_or_empty(result)
    print_success(f"Feedback saved, ID={data.get('feedback_id')}")
    print_info(_text(data.get("message"), ""))
    emit(data) if JSON_MODE else None
    return 0


def cmd_feedback_list(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get("/feedback", params={"limit": args.limit})
    if not result["success"]:
        print_api_error(result, "Feedback list")
        return 1
    data = _dict_or_empty(result)
    items = data.get("feedback") or []
    rows = [
        [_text(f.get("id")), _text(f.get("publication_id")),
         _text(f.get("original_label")), _text(f.get("corrected_label")),
         _text(f.get("created_at"), "")[:19]]
        for f in items if isinstance(f, dict)
    ]
    print_table(["ID", "Pub", "Original", "Corrected", "Created"], rows,
                title=f"Feedback ({data.get('count', len(rows))})")
    if data.get("by_label"):
        print_table(["Label", "Count"],
                    [[k, v] for k, v in data["by_label"].items()],
                    title="Distribution")
    emit(data) if JSON_MODE else None
    return 0


def _poll_training(client: APIClient, job_id: str, interval: float,
                   max_wait: float) -> int:
    started = time.perf_counter()
    last_status = ""
    while True:
        elapsed = time.perf_counter() - started
        if elapsed > max_wait:
            print_warning(f"Polling timeout ({max_wait:.0f}s). Job: {job_id}")
            return 1
        result = client.get(f"/train/status/{job_id}")
        if not result["success"]:
            print_api_error(result, "Train status")
            return 1
        data = _dict_or_empty(result)
        status = data.get("status", "unknown")
        if status != last_status:
            print_info(f"[{elapsed:.0f}s] status={status} samples={data.get('samples', 0)}")
            last_status = status
        if status == "completed":
            print_success(data.get("message", "Training complete"))
            if data.get("metrics"):
                print_json(data["metrics"], title="Training Metrics")
            emit(data) if JSON_MODE else None
            return 0
        if status == "failed":
            print_error(f"Training failed: {data.get('message')} ({data.get('error')})")
            emit(data) if JSON_MODE else None
            return 1
        time.sleep(interval)


def cmd_train(client: APIClient, args: argparse.Namespace) -> int:
    payload: Dict[str, Any] = {
        "use_feedback": not args.no_feedback,
        "epochs": args.epochs,
    }
    if args.csv:
        payload["additional_csv"] = args.csv
    result = client.post("/train", data=payload)
    if not result["success"]:
        if result.get("status") == 423:
            print_error("Басқа оқыту жүріп жатыр. /train/status қараңыз.")
        print_api_error(result, "Train")
        return 1

    data = _dict_or_empty(result)
    job_id = data.get("job_id")
    if not job_id:
        print_success(data.get("message", "Training started"))
        emit(data) if JSON_MODE else None
        return 0

    print_success(f"Training queued, job={job_id}")
    if not args.wait:
        print_info(f"Poll: sample_client.py train-status {job_id}")
        emit(data) if JSON_MODE else None
        return 0
    return _poll_training(client, job_id, args.poll_interval, args.max_wait)


def cmd_train_status(client: APIClient, args: argparse.Namespace) -> int:
    endpoint = f"/train/status/{args.job_id}" if args.job_id else "/train/status"
    result = client.get(endpoint)
    if not result["success"]:
        print_api_error(result, "Train status")
        return 1
    data = _dict_or_empty(result)
    if args.wait and data.get("status") in ("queued", "running"):
        return _poll_training(client, data["job_id"], args.poll_interval, args.max_wait)
    print_json(data, title="Training Job")
    return 0 if data.get("status") != "failed" else 1


# ============================================================================
# COMMANDS: misc
# ============================================================================
def cmd_stats(client: APIClient, args: argparse.Namespace) -> int:
    result = client.get("/statistics")
    if not result["success"]:
        print_api_error(result, "Statistics")
        return 1
    data = _dict_or_empty(result)
    rows = [
        ["Total publications", data.get("total_publications", 0)],
        ["With embeddings", data.get("with_embeddings", 0)],
        ["Feedback count", data.get("feedback_count", 0)],
        ["Recent (30d)", data.get("recent_30d", 0)],
        ["Avg per day", data.get("avg_per_day", 0)],
    ]
    print_table(["Metric", "Value"], rows, title="Statistics")
    emit(data) if JSON_MODE else None
    return 0


def cmd_backup(client: APIClient, args: argparse.Namespace) -> int:
    result = client.post("/backup")
    if not result["success"]:
        print_api_error(result, "Backup")
        return 1
    data = _dict_or_empty(result)
    print_success("Backup created")
    print_info(f"Path: {data.get('backup_path')}")
    emit(data) if JSON_MODE else None
    return 0


INTERACTIVE_COMMANDS: Dict[str, Callable] = {
    "health": cmd_health,
    "diagnose": cmd_diagnose,
    "ml-status": cmd_ml_status,
    "ml-reload": cmd_ml_reload,
    "cache-stats": cmd_cache_stats,
    "list": cmd_list,
    "count": cmd_count,
    "search": cmd_search,
    "text-search": cmd_text_search,
    "stats": cmd_stats,
    "get": cmd_get,
    "raw": cmd_raw,
    "delete": cmd_delete,
    "reanalyze": cmd_reanalyze,
    "feedback-list": cmd_feedback_list,
    "train-status": cmd_train_status,
    "backup": cmd_backup,
}


def cmd_interactive(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Интерактивті режим. 'help' — командалар, 'exit' — шығу")
    while True:
        try:
            line = input("\nscimeta> ").strip()
        except (KeyboardInterrupt, EOFError):
            print_info("\nGoodbye")
            return 0
        if not line:
            continue
        if line.lower() in ("exit", "quit", "q"):
            print_info("Goodbye")
            return 0
        if line.lower() == "help":
            print_table(["Command", "Usage"], [
                ["health", "health"],
                ["diagnose", "diagnose"],
                ["ml-status", "ml-status"],
                ["ml-reload", "ml-reload"],
                ["cache-stats", "cache-stats"],
                ["list", "list [query]"],
                ["count", "count"],
                ["search", "search <query>"],
                ["text-search", "text-search <query>"],
                ["get", "get <id>"],
                ["raw", "raw <id>"],
                ["delete", "delete <id> [--hard]"],
                ["reanalyze", "reanalyze <id>"],
                ["feedback-list", "feedback-list"],
                ["train-status", "train-status [job_id]"],
                ["stats / backup", "stats | backup"],
            ], title="Commands")
            continue

        try:
            parts = shlex.split(line)
        except ValueError as exc:
            print_error(f"Parse error: {exc}")
            continue

        name = parts[0].lower()
        handler = INTERACTIVE_COMMANDS.get(name)
        if handler is None:
            print_warning(f"Белгісіз команда: {name}")
            continue

        ns = argparse.Namespace(
            offset=0, limit=20, query=None, include_deleted=False,
            threshold=None, full=False, output=None, yes=True, hard=False,
            job_id=None, wait=False, poll_interval=5.0, max_wait=3600.0,
            verbose=False, save=None,
        )
        rest = parts[1:]
        try:
            if name in ("get", "raw", "delete", "reanalyze"):
                if not rest:
                    print_error(f"Usage: {name} <id>")
                    continue
                ns.id = int(rest[0])
                ns.hard = "--hard" in rest
                ns.full = "--full" in rest
            elif name in ("search", "text-search"):
                if not rest:
                    print_error(f"Usage: {name} <query>")
                    continue
                ns.query = " ".join(rest)
                ns.limit = 10
            elif name == "list":
                ns.query = " ".join(rest) if rest else None
            elif name == "train-status":
                ns.job_id = rest[0] if rest else None
            handler(client, ns)
        except ValueError:
            print_error("ID бүтін сан болуы керек")
        except Exception as exc:  # noqa: BLE001
            print_error(f"Command error: {exc}")
            logger.exception("interactive")


# ============================================================================
# PARSER
# ============================================================================
def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SciMeta API Client v5.0",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--api-url", default=DEFAULT_API_URL)
    parser.add_argument("--timeout", type=int, default=READ_TIMEOUT)
    parser.add_argument("--retries", type=int, default=MAX_RETRIES)
    parser.add_argument("--json", action="store_true", help="Machine-readable stdout")
    parser.add_argument("--quiet", "-q", action="store_true")
    sub = parser.add_subparsers(dest="command")

    def add(name: str, func: Callable, help_text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        return p

    add("health", cmd_health, "Health check")
    add("health-detailed", cmd_health_detailed, "Detailed diagnostics")
    add("diagnose", cmd_diagnose, "5-step API diagnostics")
    add("ml-status", cmd_ml_status, "ML models status")
    add("ml-reload", cmd_ml_reload, "Reload models without restart")
    add("cache-stats", cmd_cache_stats, "Analysis cache stats")
    add("cache-clear", cmd_cache_clear, "Clear analysis cache")

    p = add("upload", cmd_upload, "Upload document")
    p.add_argument("file")
    p.add_argument("--replace", action="store_true", help="Update existing instead of 409")
    p.add_argument("--verbose", "-v", action="store_true")
    p.add_argument("--save", "-s")

    p = add("batch-upload", cmd_batch_upload, "Upload directory")
    p.add_argument("directory")
    p.add_argument("--replace", action="store_true")
    p.add_argument("--continue-on-error", action="store_true", default=True)
    p.add_argument("--stop-on-error", dest="continue_on_error", action="store_false")
    p.add_argument("--save", "-s")

    p = add("get", cmd_get, "Get metadata")
    p.add_argument("id", type=int)

    p = add("raw", cmd_raw, "Get original text")
    p.add_argument("id", type=int)
    p.add_argument("--full", action="store_true")
    p.add_argument("--output", "-o")

    p = add("list", cmd_list, "List publications")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--query", "-q")
    p.add_argument("--include-deleted", action="store_true")

    p = add("count", cmd_count, "Count publications")
    p.add_argument("--include-deleted", action="store_true")

    p = add("search", cmd_search, "Semantic search")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--threshold", type=float, default=None)

    p = add("text-search", cmd_text_search, "Full-text search")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)

    p = add("reanalyze", cmd_reanalyze, "Reanalyze publication")
    p.add_argument("id", type=int)

    p = add("export", cmd_export, "Export metadata")
    p.add_argument("id", type=int)
    p.add_argument("--format", "-f", choices=EXPORT_FORMATS, default="json")
    p.add_argument("--output", "-o")

    p = add("delete", cmd_delete, "Delete publication")
    p.add_argument("id", type=int)
    p.add_argument("--hard", action="store_true")
    p.add_argument("--yes", "-y", action="store_true")

    p = add("feedback", cmd_feedback, "Submit category correction")
    p.add_argument("id", type=int)
    p.add_argument("label")

    p = add("feedback-list", cmd_feedback_list, "List feedback")
    p.add_argument("--limit", type=int, default=100)

    p = add("train", cmd_train, "Start training job")
    p.add_argument("--epochs", type=int, default=4)
    p.add_argument("--no-feedback", action="store_true")
    p.add_argument("--csv")
    p.add_argument("--wait", action="store_true", default=True)
    p.add_argument("--no-wait", dest="wait", action="store_false")
    p.add_argument("--poll-interval", type=float, default=5.0)
    p.add_argument("--max-wait", type=float, default=7200.0)

    p = add("train-status", cmd_train_status, "Training job status")
    p.add_argument("job_id", nargs="?", default=None)
    p.add_argument("--wait", action="store_true")
    p.add_argument("--poll-interval", type=float, default=5.0)
    p.add_argument("--max-wait", type=float, default=7200.0)

    add("stats", cmd_stats, "System statistics")
    add("backup", cmd_backup, "Create DB backup")
    add("interactive", cmd_interactive, "Interactive shell")
    return parser


def main() -> int:
    global QUIET, JSON_MODE
    parser = create_parser()
    args = parser.parse_args()
    if not getattr(args, "command", None):
        parser.print_help()
        return 1

    QUIET = bool(getattr(args, "quiet", False))
    JSON_MODE = bool(getattr(args, "json", False))

    client = APIClient(
        base_url=args.api_url,
        timeout=args.timeout,
        max_retries=args.retries,
    )
    try:
        return int(args.func(client, args) or 0)
    except KeyboardInterrupt:
        print_info("\nInterrupted")
        return 130
    except Exception as exc:  # noqa: BLE001
        print_error(f"Unexpected error: {exc}")
        logger.exception("client")
        return 1
    finally:
        client.close()


__all__ = ["APIClient", "create_parser", "main"]

if __name__ == "__main__":
    sys.exit(main())