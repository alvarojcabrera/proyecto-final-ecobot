"""Logger estructurado para observabilidad del agente.

Registra cada llamada a tool y cada respuesta final como una línea JSON
en `logs/agent_actions.jsonl`. Esto permite auditoría, análisis de uso y
detección de patrones anómalos (ver Fase 3 - Análisis Crítico).
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import LOGS_DIR

LOG_FILE = LOGS_DIR / "agent_actions.jsonl"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(event: dict[str, Any]) -> None:
    """Append-only writer. Una línea JSON por evento."""
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def new_session_id() -> str:
    """Genera un identificador de sesión corto y legible."""
    return f"sess-{uuid.uuid4().hex[:8]}"


def log_tool_call(
    session_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    result: Any,
    elapsed_ms: float,
    error: str | None = None,
) -> None:
    """Registra una invocación de tool con su latencia y resultado."""
    _write(
        {
            "ts": _now_iso(),
            "type": "tool_call",
            "session_id": session_id,
            "tool": tool_name,
            "arguments": arguments,
            "result_preview": _preview(result),
            "elapsed_ms": round(elapsed_ms, 2),
            "error": error,
        }
    )


def log_user_message(session_id: str, message: str) -> None:
    _write(
        {
            "ts": _now_iso(),
            "type": "user_message",
            "session_id": session_id,
            "message": message,
        }
    )


def log_agent_response(
    session_id: str,
    response: str,
    tool_calls_count: int,
    total_elapsed_ms: float,
) -> None:
    _write(
        {
            "ts": _now_iso(),
            "type": "agent_response",
            "session_id": session_id,
            "response_preview": response[:300],
            "tool_calls_count": tool_calls_count,
            "total_elapsed_ms": round(total_elapsed_ms, 2),
        }
    )


def log_error(session_id: str, where: str, error: str) -> None:
    _write(
        {
            "ts": _now_iso(),
            "type": "error",
            "session_id": session_id,
            "where": where,
            "error": error,
        }
    )


def _preview(value: Any, max_len: int = 400) -> Any:
    """Trunca strings largos para mantener los logs ligeros."""
    if isinstance(value, str) and len(value) > max_len:
        return value[:max_len] + "...[truncated]"
    if isinstance(value, dict):
        return {k: _preview(v, max_len) for k, v in value.items()}
    return value


class Timer:
    """Mini context manager para medir latencia."""

    def __enter__(self) -> "Timer":
        self.start = time.perf_counter()
        return self

    def __exit__(self, *exc) -> None:
        self.elapsed_ms = (time.perf_counter() - self.start) * 1000


# ─── También exponemos logging estándar para consola ─────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
console = logging.getLogger("ecobot")
