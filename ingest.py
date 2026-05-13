"""Indexa los documentos de la base de conocimiento en ChromaDB.

Ejecutar una sola vez (o cuando cambien los documentos):

    python ingest.py

Estrategia de chunking (justificada en docs/fase1_diseno_arquitectura.md):
  - Markdown (FAQ, políticas de envío): RecursiveCharacterTextSplitter
    separando por headers, párrafos y oraciones; ~600 chars / 100 overlap.
  - JSON estructurado (política de devoluciones, catálogo): un chunk semántico
    por entrada (categoría / producto) para preservar la unidad lógica.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Iterable

# Forzar UTF-8 en stdout/stderr para que los emojis y flechas no fallen
# en consolas Windows con codepage cp1252.
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except AttributeError:
    pass

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.config import (
    CHROMA_DIR,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    COLLECTION_NAME,
    EMBEDDING_MODEL,
    OLLAMA_BASE_URL,
    RAG_DOCUMENTS,
)


# ─── Loaders por tipo de documento ────────────────────────────────────────────


def _load_markdown(path: Path, source_id: str) -> list[Document]:
    """Markdown → splitter recursivo respetando jerarquía de headers."""
    text = path.read_text(encoding="utf-8")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n## ", "\n### ", "\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_text(text)
    return [
        Document(
            page_content=chunk,
            metadata={"source": source_id, "doc_type": "markdown", "chunk_id": i},
        )
        for i, chunk in enumerate(chunks)
    ]


def _load_politica_devoluciones(path: Path, source_id: str) -> list[Document]:
    """Un chunk por categoría + uno para la política general (chunking semántico)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    docs: list[Document] = []

    politica = data["politica_general"]
    docs.append(
        Document(
            page_content=(
                "Política general de devoluciones de EcoMarket. "
                f"Plazo: {politica['plazo_devolucion_dias']} días desde la compra. "
                f"Condición: {politica['condicion']} "
                f"Método de reembolso: {politica['metodo_reembolso']}"
            ),
            metadata={
                "source": source_id,
                "doc_type": "policy",
                "section": "politica_general",
            },
        )
    )

    for cat in data["categorias"]:
        body = (
            f"Categoría: {cat['categoria']}. "
            f"Devolución permitida: {'sí' if cat['devolucion_permitida'] else 'no'}. "
        )
        if cat.get("condiciones_especiales"):
            body += f"Condiciones: {cat['condiciones_especiales']} "
        if cat.get("razon"):
            body += f"Razón: {cat['razon']} "
        if cat.get("excepcion"):
            body += f"Excepción: {cat['excepcion']}"
        docs.append(
            Document(
                page_content=body.strip(),
                metadata={
                    "source": source_id,
                    "doc_type": "policy",
                    "section": "categoria",
                    "categoria": cat["categoria"],
                    "devolucion_permitida": cat["devolucion_permitida"],
                },
            )
        )

    return docs


def _load_catalogo(path: Path, source_id: str) -> list[Document]:
    """Un chunk por producto. La granularidad es perfecta para preguntas tipo
    'háblame del producto X' o 'qué stock hay de Y'."""
    data = json.loads(path.read_text(encoding="utf-8"))
    docs: list[Document] = []

    for p in data["productos"]:
        body = (
            f"Producto: {p['nombre']} (SKU {p['sku']}). "
            f"Categoría: {p['categoria']}. "
            f"Precio: ${p['precio']:,} {data['moneda']}. "
            f"Stock disponible: {p['stock']} unidades. "
            f"Descripción: {p['descripcion']} "
            f"Materiales: {', '.join(p['materiales'])}. "
            f"Garantía: {p['garantia_meses']} meses. "
        )
        if p.get("nota_devolucion"):
            body += f"Nota sobre devolución: {p['nota_devolucion']}"
        docs.append(
            Document(
                page_content=body.strip(),
                metadata={
                    "source": source_id,
                    "doc_type": "product",
                    "sku": p["sku"],
                    "categoria": p["categoria"],
                    "precio": p["precio"],
                },
            )
        )

    return docs


LOADERS = {
    "politica_devoluciones": _load_politica_devoluciones,
    "faq_ecomarket": _load_markdown,
    "politicas_envio": _load_markdown,
    "catalogo_productos": _load_catalogo,
}


def _build_documents() -> list[Document]:
    all_docs: list[Document] = []
    for source_id, path in RAG_DOCUMENTS.items():
        if not path.exists():
            print(f"  ⚠️  Documento no encontrado: {path}")
            continue
        loader = LOADERS[source_id]
        docs = loader(path, source_id)
        all_docs.extend(docs)
        print(f"  ✓ {source_id}: {len(docs)} chunks")
    return all_docs


# ─── Indexación ───────────────────────────────────────────────────────────────


def main() -> int:
    print("=" * 60)
    print("  Ingesta de base de conocimiento → ChromaDB")
    print("=" * 60)
    print(f"  Modelo de embeddings: {EMBEDDING_MODEL}")
    print(f"  Persistencia:         {CHROMA_DIR}")
    print(f"  Colección:            {COLLECTION_NAME}")
    print("=" * 60)

    print("\n[1/3] Cargando y segmentando documentos...")
    docs = _build_documents()
    if not docs:
        print("  ❌ No hay documentos para indexar. Aborto.")
        return 1
    print(f"  Total de chunks: {len(docs)}")

    print("\n[2/3] Inicializando modelo de embeddings (Ollama)...")
    try:
        embeddings = OllamaEmbeddings(
            model=EMBEDDING_MODEL,
            base_url=OLLAMA_BASE_URL,
        )
        _ = embeddings.embed_query("prueba de conexión")
        print("  ✓ Ollama responde correctamente")
    except Exception as e:
        print(f"  ❌ No se pudo conectar a Ollama: {e}")
        print("  Verifica que Ollama esté corriendo: 'ollama serve'")
        return 1

    print(f"\n[3/3] Indexando en ChromaDB → {CHROMA_DIR}...")
    CHROMA_DIR.mkdir(exist_ok=True)
    vectorstore = Chroma.from_documents(
        documents=docs,
        embedding=embeddings,
        collection_name=COLLECTION_NAME,
        persist_directory=str(CHROMA_DIR),
    )
    count = vectorstore._collection.count()
    print(f"  ✓ {count} vectores almacenados")

    print("\n" + "=" * 60)
    print("  ✅ Ingesta completada con éxito")
    print("=" * 60)
    print("  Ahora puedes ejecutar la app con:")
    print("    streamlit run app.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
