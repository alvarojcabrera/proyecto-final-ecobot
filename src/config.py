"""Configuración centralizada del proyecto."""

from __future__ import annotations

import os
from pathlib import Path

# ─── Rutas ────────────────────────────────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
CHROMA_DIR = ROOT_DIR / "chroma_db"
LOGS_DIR = ROOT_DIR / "logs"

LOGS_DIR.mkdir(exist_ok=True)

# ─── Documentos para RAG ──────────────────────────────────────────────────────
RAG_DOCUMENTS = {
    "politica_devoluciones": DATA_DIR / "politica_devoluciones.json",
    "faq_ecomarket": DATA_DIR / "faq_ecomarket.md",
    "politicas_envio": DATA_DIR / "politicas_envio.md",
    "catalogo_productos": DATA_DIR / "catalogo_productos.json",
}

# ─── Modelos Ollama ───────────────────────────────────────────────────────────
# Variables de entorno permiten override sin editar código.
LLM_MODEL = os.getenv("ECOBOT_LLM_MODEL", "qwen3.5:9b")
EMBEDDING_MODEL = os.getenv("ECOBOT_EMBED_MODEL", "embeddinggemma:latest")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

# ─── ChromaDB ─────────────────────────────────────────────────────────────────
COLLECTION_NAME = "ecomarket_kb"

# ─── RAG ──────────────────────────────────────────────────────────────────────
CHUNK_SIZE = 600
CHUNK_OVERLAP = 100
TOP_K = 4
SCORE_THRESHOLD = 0.2  # similaridad mínima para que el chunk se considere relevante

# ─── Agente ───────────────────────────────────────────────────────────────────
AGENT_TEMPERATURE = 0.2  # bajo para que las decisiones de tool-calling sean deterministas
AGENT_MAX_ITERATIONS = 6  # corta loops infinitos
