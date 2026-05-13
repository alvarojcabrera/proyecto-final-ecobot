"""Cadena RAG: recupera chunks de ChromaDB y los formatea para que el agente
pueda usarlos como contexto enriquecido."""

from __future__ import annotations

from functools import lru_cache

from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

from .config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    EMBEDDING_MODEL,
    OLLAMA_BASE_URL,
    SCORE_THRESHOLD,
    TOP_K,
)


@lru_cache(maxsize=1)
def _get_vectorstore() -> Chroma:
    """Carga ChromaDB una sola vez (cacheado). Falla con mensaje claro si la
    base no existe (es decir, si `ingest.py` no ha sido ejecutado)."""
    if not CHROMA_DIR.exists() or not any(CHROMA_DIR.iterdir()):
        raise RuntimeError(
            "La base de conocimiento no está indexada. "
            "Ejecuta primero:  python ingest.py"
        )
    embeddings = OllamaEmbeddings(
        model=EMBEDDING_MODEL,
        base_url=OLLAMA_BASE_URL,
    )
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        persist_directory=str(CHROMA_DIR),
    )


def buscar_en_kb(pregunta: str, top_k: int = TOP_K) -> str:
    """Búsqueda semántica con filtro por score.

    Devuelve un bloque de texto formateado listo para que el agente lo use
    como contexto. Si no hay matches relevantes, devuelve un mensaje claro
    para que el agente reconozca el desconocimiento en lugar de alucinar.
    """
    if not pregunta or not pregunta.strip():
        return "Pregunta vacía. No hay nada que buscar."

    vs = _get_vectorstore()
    results = vs.similarity_search_with_relevance_scores(pregunta, k=top_k)

    relevantes = [(doc, score) for doc, score in results if score >= SCORE_THRESHOLD]

    if not relevantes:
        return (
            "No se encontró información relevante en la base de conocimiento "
            "para esa pregunta. Responde al usuario que no tienes información "
            "sobre ese tema y sugiérele canales de contacto humano."
        )

    bloques = []
    for i, (doc, score) in enumerate(relevantes, start=1):
        fuente = doc.metadata.get("source", "desconocido")
        seccion = doc.metadata.get("section") or doc.metadata.get("categoria") or doc.metadata.get("sku") or ""
        cabecera = f"[Fuente {i}: {fuente}{' / ' + seccion if seccion else ''} — relevancia {score:.2f}]"
        bloques.append(f"{cabecera}\n{doc.page_content}")

    return "\n\n".join(bloques)
