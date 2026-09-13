#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SciMeta API Client — CLI для басқару.
"""

import argparse
import json
import logging
import random
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ============================================================================
# OPTIONAL DEPENDENCIES
# ============================================================================
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
    from rich.syntax import Syntax
    from rich.table import Table
    from rich import print as rprint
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
# LOGGING
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ============================================================================
# CONFIG
# ============================================================================
DEFAULT_API_URL = "http://localhost:8000"
REQUEST_TIMEOUT = 300
MAX_RETRIES = 3
RETRY_BACKOFF_FACTOR = 0.5
RETRY_JITTER_MAX = 1.0
POOL_CONNECTIONS = 10
POOL_MAXSIZE = 20
WARMUP_THRESHOLD_SECONDS = 30

class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    GRAY = "\033[90m"

# ============================================================================
# OUTPUT HELPERS
# ============================================================================
def print_success(message: str) -> None:
    if RICH_AVAILABLE and console:
        console.print(f"[bold green]✅ {message}[/bold green]")
    else:
        print(f"{Colors.GREEN}✅ {message}{Colors.RESET}")

def print_error(message: str) -> None:
    if RICH_AVAILABLE and console:
        console.print(f"[bold red]❌ {message}[/bold red]")
    else:
        print(f"{Colors.RED}❌ {message}{Colors.RESET}")

def print_warning(message: str) -> None:
    if RICH_AVAILABLE and console:
        console.print(f"[bold yellow]⚠️  {message}[/bold yellow]")
    else:
        print(f"{Colors.YELLOW}⚠️  {message}{Colors.RESET}")

def print_info(message: str) -> None:
    if RICH_AVAILABLE and console:
        console.print(f"[blue]ℹ️  {message}[/blue]")
    else:
        print(f"{Colors.BLUE}ℹ️  {message}{Colors.RESET}")

def print_json(data: Any, title: Optional[str] = None) -> None:
    json_str = json.dumps(data, indent=2, ensure_ascii=False)
    if RICH_AVAILABLE and console:
        if title:
            console.print(f"[bold]{title}[/bold]")
        console.print(Syntax(json_str, "json", theme="monokai"))
    else:
        if title:
            print(f"\n{Colors.BOLD}{title}{Colors.RESET}")
        print(json_str)

def print_table(headers: List[str], rows: List[List[Any]], title: Optional[str] = None) -> None:
    if RICH_AVAILABLE and console:
        table = Table(title=title, show_header=True, header_style="bold cyan")
        for header in headers:
            table.add_column(header)
        for row in rows:
            table.add_row(*[str(cell) for cell in row])
        console.print(table)
    else:
        if title:
            print(f"\n{Colors.BOLD}{title}{Colors.RESET}")
        col_widths = [len(h) for h in headers]
        for row in rows:
            for i, cell in enumerate(row):
                col_widths[i] = max(col_widths[i], len(str(cell)))
        header_row = " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers))
        print(header_row)
        print("-" * len(header_row))
        for row in rows:
            print(" | ".join(str(cell).ljust(col_widths[i]) for i, cell in enumerate(row)))

def print_api_error(result: Dict[str, Any], context: str = "Операция") -> None:
    error = result.get("error")
    status = result.get("status", "N/A")
    if isinstance(error, dict) and "_formatted_422" in error:
        print_error(f"{context} — ошибка валидации (HTTP 422):")
        print_table(["Параметр / Локация", "Ошибка"], error["_formatted_422"], title="Детали валидации")
    else:
        print_error(f"{context} (HTTP {status}): {error}")

# ============================================================================
# PROGRESS FILE WRAPPER
# ============================================================================
class ProgressFileWrapper:
    def __init__(self, file_obj, progress_callback=None):
        self.file_obj = file_obj
        self.progress_callback = progress_callback

    def read(self, size=-1):
        data = self.file_obj.read(size)
        if data and self.progress_callback:
            self.progress_callback(len(data))
        return data

    def __len__(self):
        try:
            current = self.file_obj.tell()
            self.file_obj.seek(0, 2)
            length = self.file_obj.tell()
            self.file_obj.seek(current)
            return length
        except (OSError, AttributeError):
            return 0

    def __getattr__(self, name):
        return getattr(self.file_obj, name)

# ============================================================================
# JITTER RETRY
# ============================================================================
class JitterRetry(Retry):
    def __init__(self, *args, jitter_max: float = 1.0, **kwargs):
        super().__init__(*args, **kwargs)
        self.jitter_max = jitter_max

    def get_backoff_time(self) -> float:
        base = super().get_backoff_time()
        if base and base > 0:
            return base + random.uniform(0, self.jitter_max)
        return base if base else 0.0

    def new(self, **kw) -> "JitterRetry":
        kw.setdefault("jitter_max", self.jitter_max)
        return super().new(**kw)

# ============================================================================
# MIME TYPE HELPER
# ============================================================================
def get_mime_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    mime_map = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".doc": "application/msword",
        ".txt": "text/plain",
        ".text": "text/plain",
        ".md": "text/markdown",
        ".rst": "text/x-rst",
    }
    return mime_map.get(ext, "application/octet-stream")

# ============================================================================
# HTTP CLIENT
# ============================================================================
@dataclass
class APIClient:
    base_url: str
    timeout: int = REQUEST_TIMEOUT
    max_retries: int = MAX_RETRIES
    _last_request_time: float = field(default=0.0, init=False, repr=False)
    _session: Optional[requests.Session] = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self._session = self._create_session()

    def _create_session(self) -> requests.Session:
        session = requests.Session()
        retry_strategy = JitterRetry(
            total=self.max_retries,
            backoff_factor=RETRY_BACKOFF_FACTOR,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS", "POST", "PATCH", "DELETE"],
            raise_on_status=False,
            jitter_max=RETRY_JITTER_MAX,
        )
        adapter = HTTPAdapter(
            max_retries=retry_strategy,
            pool_connections=POOL_CONNECTIONS,
            pool_maxsize=POOL_MAXSIZE,
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.headers.update({"Accept": "application/json", "Connection": "keep-alive", "Accept-Encoding": "gzip, deflate"})
        return session

    def _should_warmup(self) -> bool:
        if self._last_request_time == 0:
            return True
        return (time.time() - self._last_request_time) > WARMUP_THRESHOLD_SECONDS

    def warmup(self) -> bool:
        if not self._should_warmup():
            return True
        print_info(f"Warm-up: последний запрос был {int(time.time() - self._last_request_time)}с назад")
        try:
            response = self._session.get(f"{self.base_url}/health", timeout=5)
            self._last_request_time = time.time()
            if response.ok:
                print_success(f"Warm-up успешен (latency: {response.elapsed.total_seconds()*1000:.0f}мс)")
                return True
            else:
                print_warning(f"Warm-up вернул HTTP {response.status_code}")
                return False
        except Exception as e:
            print_warning(f"Warm-up неудачен: {e}")
            return False

    def _handle_response(self, response: requests.Response) -> Dict[str, Any]:
        self._last_request_time = time.time()
        content_type = response.headers.get("Content-Type", "").lower()
        if response.status_code in (200, 201, 202, 204):
            if "application/json" in content_type:
                try:
                    return {"success": True, "data": response.json()}
                except (json.JSONDecodeError, ValueError):
                    return {"success": True, "data": response.text}
            else:
                return {"success": True, "data": response.text}
        elif response.status_code == 404:
            return {"success": False, "error": "Not found", "status": 404}
        elif response.status_code == 422:
            try:
                error_json = response.json()
                detail = error_json.get("detail", error_json)
                if isinstance(detail, list) and all(isinstance(d, dict) for d in detail):
                    rows = []
                    for d in detail:
                        loc_raw = d.get("loc", [])
                        loc = " -> ".join(str(x) for x in loc_raw) if loc_raw else "—"
                        msg = d.get("msg", "")
                        rows.append([loc, msg])
                    return {"success": False, "error": {"_formatted_422": rows, "raw": detail}, "status": 422}
                else:
                    error_detail = str(detail)
            except (json.JSONDecodeError, ValueError):
                error_detail = response.text
            return {"success": False, "error": error_detail, "status": 422}
        else:
            if "application/json" in content_type:
                try:
                    error_json = response.json()
                    error_detail = error_json.get("detail", response.text)
                except (json.JSONDecodeError, ValueError):
                    error_detail = response.text
            else:
                error_detail = response.text
            return {"success": False, "error": error_detail, "status": response.status_code}

    def get(self, endpoint: str, params: Optional[Dict] = None, warmup: bool = False) -> Dict[str, Any]:
        if self._session is None:
            return {"success": False, "error": "HTTP сессия не инициализирована"}
        if warmup:
            self.warmup()
        try:
            response = self._session.get(f"{self.base_url}{endpoint}", params=params, timeout=self.timeout)
            return self._handle_response(response)
        except requests.exceptions.Timeout:
            return {"success": False, "error": "Request timeout"}
        except requests.exceptions.ConnectionError as e:
            return {"success": False, "error": f"Cannot connect to {self.base_url}: {e}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def post(self, endpoint: str, data: Optional[Dict] = None, files: Optional[Dict] = None, warmup: bool = False) -> Dict[str, Any]:
        if self._session is None:
            return {"success": False, "error": "HTTP сессия не инициализирована"}
        if warmup:
            self.warmup()
        try:
            response = self._session.post(f"{self.base_url}{endpoint}", json=data, files=files, timeout=self.timeout)
            return self._handle_response(response)
        except requests.exceptions.Timeout:
            return {"success": False, "error": "Request timeout"}
        except requests.exceptions.ConnectionError as e:
            return {"success": False, "error": f"Cannot connect to {self.base_url}: {e}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def patch(self, endpoint: str, data: Dict, warmup: bool = False) -> Dict[str, Any]:
        if self._session is None:
            return {"success": False, "error": "HTTP сессия не инициализирована"}
        if warmup:
            self.warmup()
        try:
            response = self._session.patch(f"{self.base_url}{endpoint}", json=data, timeout=self.timeout)
            return self._handle_response(response)
        except requests.exceptions.Timeout:
            return {"success": False, "error": "Request timeout"}
        except requests.exceptions.ConnectionError as e:
            return {"success": False, "error": f"Cannot connect to {self.base_url}: {e}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def delete(self, endpoint: str, params: Optional[Dict] = None, warmup: bool = False) -> Dict[str, Any]:
        if self._session is None:
            return {"success": False, "error": "HTTP сессия не инициализирована"}
        if warmup:
            self.warmup()
        try:
            response = self._session.delete(f"{self.base_url}{endpoint}", params=params, timeout=self.timeout)
            result = self._handle_response(response)
            if result.get("success"):
                time.sleep(0.5)
            return result
        except requests.exceptions.Timeout:
            return {"success": False, "error": "Request timeout"}
        except requests.exceptions.ConnectionError as e:
            return {"success": False, "error": f"Cannot connect to {self.base_url}: {e}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def close(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
                print_info("HTTP сессия закрыта")
            except Exception as e:
                logger.warning(f"Ошибка при закрытии сессии: {e}")

# ============================================================================
# COMMANDS
# ============================================================================
def cmd_health(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Checking API health...")
    result = client.get("/health")
    if result["success"]:
        data = result["data"]
        print_success(f"API is healthy (v{data.get('version', 'unknown')})")
        models = data.get("models", {})
        rows = [[name, "✅ Loaded" if loaded else "❌ Not loaded"] for name, loaded in models.items()]
        print_table(["Model", "Status"], rows, title="ML Models Status")
    else:
        print_api_error(result, context="Health check")
        return 1
    return 0

def cmd_diagnose(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Запуск диагностики...")
    print()
    print_info("[1/4] Проверка соединения...")
    start = time.time()
    try:
        response = requests.get(f"{client.base_url}/health", timeout=5)
        latency = (time.time() - start) * 1000
        if response.ok:
            print_success(f"Соединение OK (latency: {latency:.0f}мс, HTTP {response.status_code})")
        else:
            print_error(f"Соединение: HTTP {response.status_code} (latency: {latency:.0f}мс)")
    except Exception as e:
        print_error(f"Соединение неудачно: {e}")
        return 1
    print_info("[2/4] Проверка /health endpoint...")
    result = client.get("/health")
    if result["success"]:
        print_success(f"Health OK: {json.dumps(result['data'], indent=2)[:200]}")
    else:
        print_api_error(result, context="Health endpoint")
        return 1
    print_info("[3/4] Проверка GET /publications...")
    result = client.get("/publications", params={"limit": 1})
    if result["success"]:
        data = result["data"]
        count = len(data) if isinstance(data, list) else 0
        print_success(f"Publications OK: {count} записей")
    else:
        print_api_error(result, context="Publications")
    print_info("[4/4] Проверка GET /statistics...")
    result = client.get("/statistics")
    if result["success"]:
        print_success("Statistics OK")
    else:
        print_api_error(result, context="Statistics")
    print()
    print_success("Диагностика завершена")
    return 0

def cmd_ml_status(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Getting ML status...")
    result = client.get("/ml/status")
    if result["success"]:
        print_json(result["data"], title="ML Models Detailed Status")
    else:
        print_api_error(result, context="ML status")
        return 1
    return 0

def cmd_upload(client: APIClient, args: argparse.Namespace) -> int:
    file_path = Path(args.file)
    if not file_path.exists():
        print_error(f"File not found: {file_path}")
        return 1
    if not file_path.is_file():
        print_error(f"Not a file: {file_path}")
        return 1
    file_size = file_path.stat().st_size
    print_info(f"Uploading {file_path.name} ({file_size / 1024:.1f} KB)...")
    client.warmup()
    mime_type = get_mime_type(file_path.name)
    if TQDM_AVAILABLE and file_size > 1024 * 1024:
        with open(file_path, "rb") as f:
            with tqdm(total=file_size, unit="B", unit_scale=True, desc="Uploading") as pbar:
                wrapped = ProgressFileWrapper(f, pbar.update)
                files = {"file": (file_path.name, wrapped, mime_type)}
                result = client.post("/upload", files=files)
    else:
        with open(file_path, "rb") as f:
            files = {"file": (file_path.name, f, mime_type)}
            result = client.post("/upload", files=files)
    if result["success"]:
        data = result["data"]
        pub_id = data.get("id")
        metadata = data.get("metadata", {})
        print_success(f"Uploaded successfully! ID: {pub_id}")
        rows = [
            ["Title", metadata.get("title", "N/A")],
            ["Authors", ", ".join(metadata.get("authors", [])) or "N/A"],
            ["Year", str(metadata.get("year", "N/A"))],
            ["Language", metadata.get("language", "N/A")],
            ["Category", (metadata.get("classification") or {}).get("label", "N/A")],
            ["Confidence", f"{(metadata.get('classification') or {}).get('confidence', 0):.2%}"],
            ["Keywords", ", ".join(metadata.get("keywords", [])[:5]) or "N/A"],
            ["References", str(metadata.get("num_references", 0))],
            ["DOI", metadata.get("doi", "N/A")],
        ]
        print_table(["Field", "Value"], rows, title="Extracted Metadata")
        if args.verbose:
            print_json(data, title="Full Response")
        if args.save:
            output_path = Path(args.save)
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            print_info(f"Saved to {output_path}")
    else:
        print_api_error(result, context="Upload failed")
        return 1
    return 0

def cmd_batch_upload(client: APIClient, args: argparse.Namespace) -> int:
    dir_path = Path(args.directory)
    if not dir_path.exists():
        print_error(f"Directory not found: {dir_path}")
        return 1
    if not dir_path.is_dir():
        print_error(f"Not a directory: {dir_path}")
        return 1
    extensions = {".pdf", ".docx", ".doc", ".txt"}
    files = [f for f in dir_path.iterdir() if f.is_file() and f.suffix.lower() in extensions]
    if not files:
        print_warning(f"No supported files found in {dir_path}")
        return 0
    print_info(f"Found {len(files)} files to upload")
    client.warmup()
    results = []
    for file_path in files:
        print_info(f"\nUploading {file_path.name}...")
        mime_type = get_mime_type(file_path.name)
        with open(file_path, "rb") as f:
            files_dict = {"file": (file_path.name, f, mime_type)}
            result = client.post("/upload", files=files_dict)
        if result["success"]:
            data = result["data"]
            pub_id = data.get("id")
            title = (data.get("metadata") or {}).get("title", "N/A")
            print_success(f"  ✓ ID: {pub_id} - {title[:50]}")
            results.append({"file": file_path.name, "id": pub_id, "status": "success"})
        else:
            err = result.get("error")
            if isinstance(err, dict) and "_formatted_422" in err:
                print_error(f"  ✗ Failed (validation):")
                print_table(["Параметр", "Ошибка"], err["_formatted_422"])
            else:
                print_error(f"  ✗ Failed: {err}")
            results.append({"file": file_path.name, "status": "failed", "error": str(err)})
    success_count = sum(1 for r in results if r["status"] == "success")
    print_info(f"\nBatch upload complete: {success_count}/{len(files)} successful")
    if args.save:
        output_path = Path(args.save)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print_info(f"Results saved to {output_path}")
    return 0 if success_count == len(files) else 1

def cmd_get(client: APIClient, args: argparse.Namespace) -> int:
    pub_id = args.id
    print_info(f"Getting metadata for publication #{pub_id}...")
    result = client.get(f"/metadata/{pub_id}")
    if result["success"]:
        print_json(result["data"], title=f"Publication #{pub_id} Metadata")
    else:
        print_api_error(result, context=f"Get publication #{pub_id}")
        return 1
    return 0

def cmd_list(client: APIClient, args: argparse.Namespace) -> int:
    print_info(f"Listing publications (offset={args.offset}, limit={args.limit})...")
    params = {"offset": args.offset, "limit": args.limit}
    if args.query:
        params["q"] = args.query
    result = client.get("/publications", params=params)
    if result["success"]:
        publications = result["data"]
        if not publications:
            print_warning("No publications found")
            return 0
        rows = []
        for pub in publications:
            metadata = pub.get("metadata", {})
            classification = metadata.get("classification") or {}
            rows.append([
                pub.get("id"),
                (metadata.get("title") or pub.get("title", "N/A"))[:40],
                ", ".join((metadata.get("authors") or [])[:2]) or "N/A",
                metadata.get("year", "N/A"),
                classification.get("label", "N/A"),
                pub.get("createdAt", "")[:10],
            ])
        print_table(["ID", "Title", "Authors", "Year", "Category", "Created"], rows, title=f"Publications ({len(publications)} total)")
    else:
        print_api_error(result, context="List publications")
        return 1
    return 0

def cmd_search(client: APIClient, args: argparse.Namespace) -> int:
    query = args.query
    print_info(f"Searching for: '{query}' (limit={args.limit})...")
    result = client.post("/search", data={"query": query, "limit": args.limit})
    if result["success"]:
        results = result["data"].get("results", [])
        if not results:
            print_warning("No results found")
            return 0
        rows = []
        for r in results:
            rows.append([r.get("serverId"), (r.get("title") or "N/A")[:50], f"{r.get('similarity', 0):.2%}"])
        print_table(["ID", "Title", "Similarity"], rows, title=f"Search Results ({len(results)} found)")
    else:
        print_api_error(result, context="Search")
        return 1
    return 0

def cmd_text_search(client: APIClient, args: argparse.Namespace) -> int:
    query = args.query
    print_info(f"Text search for: '{query}' (limit={args.limit})...")
    params = {"q": query, "limit": args.limit}
    result = client.get("/search", params=params)
    if result["success"]:
        results = result["data"]
        if not results:
            print_warning("No results found")
            return 0
        rows = []
        for r in results:
            metadata = r.get("metadata", {})
            rows.append([
                r.get("id"),
                (metadata.get("title") or r.get("title", "N/A"))[:50],
                ", ".join((metadata.get("authors") or [])[:2]) or "N/A",
                metadata.get("year", "N/A"),
            ])
        print_table(["ID", "Title", "Authors", "Year"], rows, title=f"Text Search Results ({len(results)} found)")
    else:
        print_api_error(result, context="Text search")
        return 1
    return 0

def cmd_feedback(client: APIClient, args: argparse.Namespace) -> int:
    pub_id = args.id
    label = args.label
    print_info(f"Submitting feedback for publication #{pub_id}: {label}")
    result = client.post("/feedback", data={"publication_id": pub_id, "corrected_label": label})
    if result["success"]:
        data = result["data"]
        print_success(f"Feedback saved! ID: {data.get('feedback_id')}")
        print_info(data.get("message", ""))
    else:
        print_api_error(result, context="Submit feedback")
        return 1
    return 0

def cmd_train(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Starting model training...")
    print_warning("This may take several minutes!")
    client.warmup()
    result = client.post("/train", data={"use_feedback": not args.no_feedback, "epochs": args.epochs, "additional_csv": args.csv})
    if result["success"]:
        data = result["data"]
        print_success("Training complete!")
        print_info(f"Samples used: {data.get('samples', 0)}")
        print_info(data.get("message", ""))
        if data.get("metrics"):
            print_json(data["metrics"], title="Training Metrics")
    else:
        print_api_error(result, context="Training")
        return 1
    return 0

def cmd_export(client: APIClient, args: argparse.Namespace) -> int:
    pub_id = args.id
    format_ = args.format
    print_info(f"Exporting publication #{pub_id} as {format_}...")
    result = client.get(f"/metadata/{pub_id}/export", params={"format": format_})
    if result["success"]:
        data = result["data"]
        if args.output:
            output_path = Path(args.output)
            with open(output_path, "w", encoding="utf-8") as f:
                if isinstance(data, dict):
                    json.dump(data, f, indent=2, ensure_ascii=False)
                else:
                    f.write(str(data))
            print_success(f"Exported to {output_path}")
        else:
            if format_ == "json":
                print_json(data, title=f"Publication #{pub_id} ({format_})")
            else:
                print(f"\n{Colors.BOLD}Publication #{pub_id} ({format_}){Colors.RESET}\n")
                print(data)
    else:
        print_api_error(result, context="Export")
        return 1
    return 0

def cmd_delete(client: APIClient, args: argparse.Namespace) -> int:
    pub_id = args.id
    hard = args.hard
    if not args.yes:
        response = input(f"Delete publication #{pub_id} ({'hard' if hard else 'soft'})? [y/N]: ")
        if response.lower() != "y":
            print_info("Cancelled")
            return 0
    print_info(f"Deleting publication #{pub_id} ({'hard' if hard else 'soft'})...")
    result = client.delete(f"/metadata/{pub_id}", params={"hard": hard}, warmup=True)
    if result["success"]:
        print_success(f"Publication #{pub_id} deleted")
        print_info("⏳ 500мс задержка для SQLite cleanup (можно сразу upload делать)")
    else:
        print_api_error(result, context="Delete")
        return 1
    return 0

def cmd_reanalyze(client: APIClient, args: argparse.Namespace) -> int:
    pub_id = args.id
    print_info(f"Reanalyzing publication #{pub_id}...")
    print_warning("This may take up to 60 seconds")
    result = client.post(f"/reanalyze/{pub_id}", warmup=True)
    if result["success"]:
        print_success("Reanalysis complete!")
        print_json(result["data"], title="New Metadata")
    else:
        print_api_error(result, context="Reanalyze")
        return 1
    return 0

def cmd_stats(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Getting statistics...")
    result = client.get("/statistics")
    if result["success"]:
        data = result["data"]
        rows = [
            ["Total Publications", data.get("total_publications", 0)],
            ["With Embeddings", data.get("with_embeddings", 0)],
            ["Feedback Count", data.get("feedback_count", 0)],
            ["Recent (30d)", data.get("recent_30d", 0)],
            ["Avg per day", data.get("avg_per_day", 0)],
        ]
        print_table(["Metric", "Value"], rows, title="System Statistics")
    else:
        print_api_error(result, context="Statistics")
        return 1
    return 0

def cmd_backup(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Creating database backup...")
    result = client.post("/backup")
    if result["success"]:
        data = result["data"]
        print_success("Backup created!")
        print_info(f"Path: {data.get('backup_path')}")
    else:
        print_api_error(result, context="Backup")
        return 1
    return 0

def cmd_interactive(client: APIClient, args: argparse.Namespace) -> int:
    print_info("Entering interactive mode (type 'help' for commands, 'exit' to quit)")
    commands = {
        "health": cmd_health, "diagnose": cmd_diagnose, "ml-status": cmd_ml_status,
        "list": cmd_list, "search": cmd_search, "stats": cmd_stats,
        "get": cmd_get, "delete": cmd_delete,
    }
    while True:
        try:
            user_input = input("\nscimeta> ").strip()
            if not user_input:
                continue
            if user_input.lower() in ["exit", "quit", "q"]:
                print_info("Goodbye!")
                break
            if user_input.lower() == "help":
                print_info("Available commands:")
                print("  health         — Health check")
                print("  diagnose       — Network diagnostics")
                print("  ml-status      — ML models status")
                print("  list [query]   — List publications")
                print("  search <query> — Semantic search")
                print("  stats          — System statistics")
                print("  get <id>       — Get metadata by ID")
                print("  delete <id> [--hard] — Delete publication")
                print("  exit (quit)    — Exit interactive mode")
                continue
            parts = user_input.split()
            cmd_name = parts[0].lower()
            if cmd_name not in commands:
                print_warning(f"Unknown command: {cmd_name}")
                continue
            class Args:
                pass
            cmd_args = Args()
            try:
                if cmd_name == "search":
                    if len(parts) < 2:
                        print_error("Usage: search <query>")
                        continue
                    cmd_args.query = " ".join(parts[1:])
                    cmd_args.limit = 10
                elif cmd_name == "list":
                    cmd_args.offset = 0
                    cmd_args.limit = 20
                    cmd_args.query = " ".join(parts[1:]) if len(parts) > 1 else None
                elif cmd_name == "get":
                    if len(parts) < 2:
                        print_error("Usage: get <id>")
                        continue
                    try:
                        cmd_args.id = int(parts[1])
                    except ValueError:
                        print_error("ID должен быть целым числом")
                        continue
                elif cmd_name == "delete":
                    if len(parts) < 2:
                        print_error("Usage: delete <id> [--hard]")
                        continue
                    try:
                        cmd_args.id = int(parts[1])
                    except ValueError:
                        print_error("ID должен быть целым числом")
                        continue
                    cmd_args.hard = "--hard" in parts
                    cmd_args.yes = True
                commands[cmd_name](client, cmd_args)
            except Exception as e:
                print_error(f"Command execution error: {e}")
                logger.exception("Interactive command error")
        except KeyboardInterrupt:
            print_info("\nGoodbye!")
            break
        except EOFError:
            print_info("\nEOF received. Goodbye!")
            break
        except Exception as e:
            print_error(f"Error: {e}")
            logger.exception("Interactive mode error")
    return 0

# ============================================================================
# MAIN
# ============================================================================
def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SciMeta API Client — CLI для работы с Backend API", formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help=f"Base URL API ({DEFAULT_API_URL})")
    parser.add_argument("--timeout", type=int, default=REQUEST_TIMEOUT, help=f"Request timeout в секундах ({REQUEST_TIMEOUT})")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    health_parser = subparsers.add_parser("health", help="Health check")
    health_parser.set_defaults(func=cmd_health)
    diagnose_parser = subparsers.add_parser("diagnose", help="Полная диагностика сети и API")
    diagnose_parser.set_defaults(func=cmd_diagnose)
    ml_status_parser = subparsers.add_parser("ml-status", help="ML models status")
    ml_status_parser.set_defaults(func=cmd_ml_status)
    upload_parser = subparsers.add_parser("upload", help="Upload file")
    upload_parser.add_argument("file", help="Path to file")
    upload_parser.add_argument("--verbose", "-v", action="store_true", help="Show full response")
    upload_parser.add_argument("--save", "-s", help="Save response to file")
    upload_parser.set_defaults(func=cmd_upload)
    batch_parser = subparsers.add_parser("batch-upload", help="Batch upload files")
    batch_parser.add_argument("directory", help="Directory with files")
    batch_parser.add_argument("--save", "-s", help="Save results to file")
    batch_parser.set_defaults(func=cmd_batch_upload)
    get_parser = subparsers.add_parser("get", help="Get metadata by ID")
    get_parser.add_argument("id", type=int, help="Publication ID")
    get_parser.set_defaults(func=cmd_get)
    list_parser = subparsers.add_parser("list", help="List publications")
    list_parser.add_argument("--offset", type=int, default=0, help="Offset")
    list_parser.add_argument("--limit", type=int, default=20, help="Limit")
    list_parser.add_argument("--query", "-q", help="Search query")
    list_parser.set_defaults(func=cmd_list)
    search_parser = subparsers.add_parser("search", help="Semantic search")
    search_parser.add_argument("query", help="Search query")
    search_parser.add_argument("--limit", type=int, default=10, help="Max results")
    search_parser.set_defaults(func=cmd_search)
    text_search_parser = subparsers.add_parser("text-search", help="Full-text search")
    text_search_parser.add_argument("query", help="Search query")
    text_search_parser.add_argument("--limit", type=int, default=20, help="Max results")
    text_search_parser.set_defaults(func=cmd_text_search)
    feedback_parser = subparsers.add_parser("feedback", help="Submit feedback")
    feedback_parser.add_argument("id", type=int, help="Publication ID")
    feedback_parser.add_argument("label", help="Corrected label")
    feedback_parser.set_defaults(func=cmd_feedback)
    train_parser = subparsers.add_parser("train", help="Train model")
    train_parser.add_argument("--epochs", type=int, default=2, help="Number of epochs")
    train_parser.add_argument("--no-feedback", action="store_true", help="Don't use feedback")
    train_parser.add_argument("--csv", help="Additional CSV file")
    train_parser.set_defaults(func=cmd_train)
    export_parser = subparsers.add_parser("export", help="Export metadata")
    export_parser.add_argument("id", type=int, help="Publication ID")
    export_parser.add_argument("--format", "-f", choices=["json", "xml", "bibtex", "dublin"], default="json", help="Export format")
    export_parser.add_argument("--output", "-o", help="Output file")
    export_parser.set_defaults(func=cmd_export)
    delete_parser = subparsers.add_parser("delete", help="Delete publication")
    delete_parser.add_argument("id", type=int, help="Publication ID")
    delete_parser.add_argument("--hard", action="store_true", help="Hard delete")
    delete_parser.add_argument("--yes", "-y", action="store_true", help="Skip confirmation")
    delete_parser.set_defaults(func=cmd_delete)
    reanalyze_parser = subparsers.add_parser("reanalyze", help="Reanalyze publication")
    reanalyze_parser.add_argument("id", type=int, help="Publication ID")
    reanalyze_parser.set_defaults(func=cmd_reanalyze)
    stats_parser = subparsers.add_parser("stats", help="Get statistics")
    stats_parser.set_defaults(func=cmd_stats)
    backup_parser = subparsers.add_parser("backup", help="Create backup")
    backup_parser.set_defaults(func=cmd_backup)
    interactive_parser = subparsers.add_parser("interactive", help="Interactive mode")
    interactive_parser.set_defaults(func=cmd_interactive)
    return parser

def main() -> int:
    parser = create_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 1
    client = APIClient(base_url=args.api_url, timeout=args.timeout)
    try:
        return args.func(client, args)
    except KeyboardInterrupt:
        print_info("\nInterrupted")
        return 1
    except Exception as e:
        print_error(f"Unexpected error: {e}")
        logger.exception("Unexpected error")
        return 1
    finally:
        client.close()

if __name__ == "__main__":
    sys.exit(main())