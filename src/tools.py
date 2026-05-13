"""Definición de las herramientas del agente EcoBot.

Cuatro tools en total:
  1. consultar_estado_pedido
  2. verificar_elegibilidad_devolucion
  3. generar_etiqueta_devolucion       (con guardrail: requiere elegibilidad)
  4. consultar_base_conocimiento       (RAG)

Cada tool devuelve siempre un string (formato amigable para el LLM) y
maneja errores devolviendo un mensaje estructurado en lugar de propagar
excepciones, lo que ayuda al agente a razonar sobre el fallo y reintentar
o responder con cortesía al usuario.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

from .config import DATA_DIR
from .logger import Timer, log_tool_call
from .rag import buscar_en_kb


# ─── Cache de datos ───────────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _cargar_pedidos() -> list[dict[str, Any]]:
    with (DATA_DIR / "base_datos_pedidos.json").open(encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _cargar_politica() -> dict[str, Any]:
    with (DATA_DIR / "politica_devoluciones.json").open(encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _cargar_catalogo() -> dict[str, Any]:
    with (DATA_DIR / "catalogo_productos.json").open(encoding="utf-8") as f:
        return json.load(f)


# ─── Helpers ──────────────────────────────────────────────────────────────────


_RMA_AUTORIZADOS: set[tuple[str, str]] = set()
"""Guardrail: claves (numero_pedido, producto) que ya pasaron verificación
de elegibilidad. `generar_etiqueta_devolucion` solo procesa autorizaciones
presentes en este set."""

# Sesión actual — se inyecta desde app.py
_current_session: dict[str, str] = {"id": "no-session"}


def set_session_id(session_id: str) -> None:
    _current_session["id"] = session_id


def _sid() -> str:
    return _current_session["id"]


def _buscar_pedido(numero_pedido: str) -> dict[str, Any] | None:
    numero_pedido = (numero_pedido or "").strip().upper()
    for p in _cargar_pedidos():
        if p["numero_pedido"].upper() == numero_pedido:
            return p
    return None


def _matchear_categoria(producto: str, politica: dict[str, Any]) -> dict[str, Any] | None:
    """Heurística simple: busca palabras clave del nombre del producto en las
    categorías. Para producción se usaría un clasificador o una tabla SKU→categoría."""
    producto_lower = producto.lower()
    palabras_clave = {
        "Botellas y termos reutilizables": ["botella", "termo"],
        "Bolsas reutilizables": ["bolsa", "mochila"],
        "Cubiertos y utensilios de bambú": ["cubierto", "pitillo", "utensilio", "bambú"],
        "Productos de higiene personal": ["cepillo", "shampoo", "desodorante", "jabón", "luffa", "esponja"],
        "Protectores solares y cosméticos naturales": ["protector solar", "cosmético", "desmaquillante"],
        "Productos perecederos y alimentos": ["aceite", "infusión", "snack", "alimento"],
        "Electrónicos solares y gadgets ecológicos": ["panel solar", "cargador solar", "solar"],
        "Kits y combos": ["kit", "combo"],
        "Compostadores y artículos para jardín": ["compostador", "jardín"],
        "Filtros de agua": ["filtro"],
    }
    for cat in politica["categorias"]:
        for kw in palabras_clave.get(cat["categoria"], []):
            if kw in producto_lower:
                return cat
    return None


def _detectar_excepcion(motivo: str) -> str | None:
    """Detecta si el motivo activa una excepción de la política (defecto,
    vencimiento, daño). Devuelve la etiqueta de excepción o None."""
    motivo_lower = (motivo or "").lower()
    patrones = {
        "defecto": ["defectuoso", "defecto", "roto", "rota", "dañado", "no funciona", "fábrica"],
        "vencido": ["vencido", "caducado", "vencimiento"],
        "alergia_reaccion": ["alergia", "alérgico", "reacción", "irritación"],
        "sello_violado": ["sello roto", "sello violado", "abierto al recibir"],
    }
    for etiqueta, kws in patrones.items():
        if any(kw in motivo_lower for kw in kws):
            return etiqueta
    return None


def _dias_desde(fecha_iso: str) -> int:
    d = datetime.strptime(fecha_iso, "%Y-%m-%d").date()
    return (date.today() - d).days


# ─── Tool 1: consultar_estado_pedido ──────────────────────────────────────────


@tool
def consultar_estado_pedido(numero_pedido: str) -> str:
    """Consulta el estado actual de un pedido de EcoMarket.

    Devuelve información operativa: estado, fechas, transportadora, número
    de seguimiento y enlace de rastreo. Útil para responder preguntas del tipo
    "¿dónde está mi pedido?" o "¿cuándo llega mi orden?".

    Args:
        numero_pedido: Número del pedido en formato ECO-XXXXX (ej: ECO-10001).
    """
    with Timer() as t:
        error = None
        try:
            if not numero_pedido or not numero_pedido.strip():
                resultado = "Error: el número de pedido es obligatorio."
                error = "numero_pedido_vacio"
            elif not re.match(r"^ECO-\d{4,}$", numero_pedido.strip().upper()):
                resultado = (
                    f"Error: formato inválido '{numero_pedido}'. "
                    "Debe ser ECO-XXXXX (ej: ECO-10001)."
                )
                error = "formato_invalido"
            else:
                pedido = _buscar_pedido(numero_pedido)
                if not pedido:
                    resultado = (
                        f"No encontré ningún pedido con número {numero_pedido.upper()}. "
                        "Verifica que el número esté escrito correctamente."
                    )
                    error = "pedido_no_encontrado"
                else:
                    resultado = json.dumps(pedido, ensure_ascii=False, indent=2)
        except Exception as e:
            resultado = f"Error inesperado al consultar el pedido: {e}"
            error = str(e)

    log_tool_call(
        _sid(),
        "consultar_estado_pedido",
        {"numero_pedido": numero_pedido},
        resultado,
        t.elapsed_ms,
        error=error,
    )
    return resultado


# ─── Tool 2: verificar_elegibilidad_devolucion ────────────────────────────────


@tool
def verificar_elegibilidad_devolucion(
    numero_pedido: str, producto: str, motivo: str
) -> str:
    """Verifica si una solicitud de devolución es elegible según la política de EcoMarket.

    Cruza el pedido (estado, fecha, productos contenidos) con la política de
    devoluciones por categoría. Detecta excepciones (defectos, vencimiento,
    sello violado) que pueden anular una restricción por categoría.

    Args:
        numero_pedido: Número del pedido (ECO-XXXXX).
        producto: Nombre o descripción del producto a devolver.
        motivo: Razón que da el cliente para la devolución.
    """
    with Timer() as t:
        error = None
        resultado_dict: dict[str, Any] = {
            "numero_pedido": numero_pedido,
            "producto": producto,
        }
        try:
            pedido = _buscar_pedido(numero_pedido)
            if not pedido:
                error = "pedido_no_encontrado"
                resultado_dict.update({
                    "elegible": False,
                    "razon": f"No existe el pedido {numero_pedido}.",
                })
            else:
                resultado_dict["cliente"] = pedido["cliente"]
                producto_en_pedido = any(
                    producto.lower() in p.lower() or p.lower() in producto.lower()
                    for p in pedido["productos"]
                )
                if not producto_en_pedido:
                    error = "producto_no_en_pedido"
                    resultado_dict.update({
                        "elegible": False,
                        "razon": (
                            f"El producto '{producto}' no aparece en el pedido "
                            f"{numero_pedido}. Productos del pedido: "
                            f"{', '.join(pedido['productos'])}."
                        ),
                    })
                else:
                    politica = _cargar_politica()
                    dias = _dias_desde(pedido["fecha_pedido"])
                    plazo = politica["politica_general"]["plazo_devolucion_dias"]
                    dentro_plazo = dias <= plazo
                    resultado_dict.update({
                        "dias_desde_compra": dias,
                        "plazo_maximo_dias": plazo,
                        "dentro_de_plazo": dentro_plazo,
                    })

                    categoria = _matchear_categoria(producto, politica)
                    if not categoria:
                        error = "categoria_no_identificada"
                        resultado_dict.update({
                            "elegible": False,
                            "razon": (
                                "No pude identificar automáticamente la categoría "
                                "del producto. Recomienda contactar a "
                                "devoluciones@ecomarket.com para revisión manual."
                            ),
                        })
                    else:
                        resultado_dict["categoria"] = categoria["categoria"]
                        excepcion = _detectar_excepcion(motivo)
                        resultado_dict["excepcion_detectada"] = excepcion

                        if not dentro_plazo:
                            resultado_dict.update({
                                "elegible": False,
                                "razon": (
                                    f"Han pasado {dias} días desde la compra, "
                                    f"excede el plazo de {plazo} días."
                                ),
                            })
                            error = "fuera_de_plazo"
                        elif categoria["devolucion_permitida"]:
                            resultado_dict.update({
                                "elegible": True,
                                "condiciones": categoria.get("condiciones_especiales", ""),
                                "razon": "Producto elegible según la categoría y dentro del plazo.",
                            })
                            _RMA_AUTORIZADOS.add(
                                (numero_pedido.upper().strip(), producto.strip().lower())
                            )
                        elif excepcion:
                            resultado_dict.update({
                                "elegible": False,
                                "excepcion_aplicable": True,
                                "razon": categoria.get("razon", ""),
                                "excepcion_descripcion": categoria.get("excepcion", ""),
                                "ruta_excepcion": (
                                    f"El motivo del cliente ({excepcion}) puede activar la "
                                    f"excepción. Requiere validación humana con evidencia. "
                                    f"Dirige al cliente a devoluciones@ecomarket.com adjuntando fotos."
                                ),
                            })
                        else:
                            resultado_dict.update({
                                "elegible": False,
                                "excepcion_aplicable": False,
                                "razon": categoria.get("razon", "Categoría no elegible."),
                                "alternativa": (
                                    "Ofrecer cupón de buena voluntad o contacto con "
                                    "agente humano."
                                ),
                            })
        except Exception as e:
            error = str(e)
            resultado_dict.update({"elegible": False, "error": str(e)})

        resultado = json.dumps(resultado_dict, ensure_ascii=False, indent=2)

    log_tool_call(
        _sid(),
        "verificar_elegibilidad_devolucion",
        {"numero_pedido": numero_pedido, "producto": producto, "motivo": motivo},
        resultado,
        t.elapsed_ms,
        error=error,
    )
    return resultado


# ─── Tool 3: generar_etiqueta_devolucion (con guardrail) ──────────────────────


@tool
def generar_etiqueta_devolucion(numero_pedido: str, producto: str) -> str:
    """Genera la etiqueta de envío para una devolución previamente aprobada.

    IMPORTANTE: esta herramienta sólo funciona si antes se ejecutó
    `verificar_elegibilidad_devolucion` con resultado positivo para el mismo
    pedido y producto. Si no, la devuelve un error y le pide al agente
    ejecutar primero la verificación.

    Args:
        numero_pedido: Número del pedido (ECO-XXXXX).
        producto: Nombre exacto del producto a devolver.
    """
    with Timer() as t:
        error = None
        clave = (
            (numero_pedido or "").upper().strip(),
            (producto or "").strip().lower(),
        )
        try:
            if clave not in _RMA_AUTORIZADOS:
                error = "no_autorizado"
                resultado_dict = {
                    "exito": False,
                    "error": "devolucion_no_autorizada",
                    "mensaje": (
                        "No puedo generar la etiqueta sin verificar antes la "
                        "elegibilidad. Por favor llama primero a "
                        "verificar_elegibilidad_devolucion con los mismos datos."
                    ),
                }
            else:
                pedido = _buscar_pedido(numero_pedido)
                rma_id = f"RMA-{uuid.uuid4().hex[:6].upper()}"
                etiqueta_id = f"ECO-RET-{uuid.uuid4().hex[:8].upper()}"
                transportadora = pedido.get("transportadora") or "Servientrega"
                hoy = date.today()
                resultado_dict = {
                    "exito": True,
                    "id_devolucion": rma_id,
                    "codigo_etiqueta": etiqueta_id,
                    "transportadora": transportadora,
                    "url_etiqueta_pdf": (
                        f"https://ecomarket.com/devoluciones/etiqueta/{etiqueta_id}.pdf"
                    ),
                    "valido_hasta": (hoy + timedelta(days=14)).isoformat(),
                    "instrucciones": [
                        "Descarga la etiqueta en PDF desde el enlace anterior e imprímela.",
                        "Empaca el producto en su empaque original con todos sus accesorios.",
                        "Adhiere la etiqueta visible al exterior del paquete.",
                        f"Lleva el paquete a cualquier punto {transportadora} (envío gratuito).",
                        "El reembolso se procesará en 5 a 10 días hábiles tras recibir el producto.",
                    ],
                }
        except Exception as e:
            error = str(e)
            resultado_dict = {"exito": False, "error": str(e)}

        resultado = json.dumps(resultado_dict, ensure_ascii=False, indent=2)

    log_tool_call(
        _sid(),
        "generar_etiqueta_devolucion",
        {"numero_pedido": numero_pedido, "producto": producto},
        resultado,
        t.elapsed_ms,
        error=error,
    )
    return resultado


# ─── Tool 4: consultar_base_conocimiento (RAG) ────────────────────────────────


@tool
def consultar_base_conocimiento(pregunta: str) -> str:
    """Busca información en la base de conocimiento de EcoMarket usando RAG.

    Útil para preguntas generales sobre la empresa, sus políticas (devoluciones,
    envíos), preguntas frecuentes o información de productos del catálogo
    (precio, stock, materiales). NO usar para acciones sobre pedidos específicos
    — para eso existen las otras tools.

    Args:
        pregunta: La pregunta o tema a buscar. Sé específico (ej: 'tiempo de
                  envío a ciudades intermedias' es mejor que 'envíos').
    """
    with Timer() as t:
        error = None
        try:
            resultado = buscar_en_kb(pregunta)
        except Exception as e:
            error = str(e)
            resultado = f"Error al consultar la base de conocimiento: {e}"

    log_tool_call(
        _sid(),
        "consultar_base_conocimiento",
        {"pregunta": pregunta},
        resultado,
        t.elapsed_ms,
        error=error,
    )
    return resultado


# ─── Lista de exportación ─────────────────────────────────────────────────────


ALL_TOOLS = [
    consultar_estado_pedido,
    verificar_elegibilidad_devolucion,
    generar_etiqueta_devolucion,
    consultar_base_conocimiento,
]
