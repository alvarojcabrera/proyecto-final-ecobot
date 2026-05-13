"""Smoke test: verifica que RAG, tools y agente respondan.

Ejecutar:
    python test_smoke.py
"""

from __future__ import annotations

import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except AttributeError:
    pass

from src.agent import run_agent
from src.rag import buscar_en_kb
from src.tools import (
    consultar_estado_pedido,
    verificar_elegibilidad_devolucion,
    generar_etiqueta_devolucion,
)


def hr(title: str) -> None:
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def main() -> None:
    # ─── 1. RAG aislado ───────────────────────────────────────────────────────
    hr("TEST 1 — RAG: '¿cuánto cuesta el envío a Cali?'")
    res = buscar_en_kb("cuánto cuesta el envío a Cali")
    print(res[:800])

    # ─── 2. Tools aisladas ────────────────────────────────────────────────────
    hr("TEST 2 — Tool: consultar_estado_pedido('ECO-10002')")
    print(consultar_estado_pedido.invoke({"numero_pedido": "ECO-10002"})[:500])

    hr("TEST 3 — Tool: consultar_estado_pedido('ECO-99999')")
    print(consultar_estado_pedido.invoke({"numero_pedido": "ECO-99999"}))

    hr("TEST 4 — Tool: verificar_elegibilidad (botella ECO-10001)")
    print(
        verificar_elegibilidad_devolucion.invoke(
            {
                "numero_pedido": "ECO-10001",
                "producto": "Botella reutilizable de acero 750ml",
                "motivo": "no me gustó el color",
            }
        )
    )

    hr("TEST 5 — Tool: generar_etiqueta (debería funcionar tras test 4)")
    print(
        generar_etiqueta_devolucion.invoke(
            {
                "numero_pedido": "ECO-10001",
                "producto": "Botella reutilizable de acero 750ml",
            }
        )
    )

    hr("TEST 6 — Tool: generar_etiqueta SIN verificación (debe rechazar)")
    print(
        generar_etiqueta_devolucion.invoke(
            {"numero_pedido": "ECO-10010", "producto": "Kit completo zero waste"}
        )
    )

    # ─── 3. Agente end-to-end (un prompt simple) ──────────────────────────────
    hr("TEST 7 — Agente: '¿Dónde está mi pedido ECO-10002?'")
    result = run_agent("¿Dónde está mi pedido ECO-10002?", session_id="smoke-test")
    print(f"\nRESPUESTA DEL AGENTE:\n{result['output']}")
    print(f"\nTOOLS USADAS: {result['tool_calls_count']}")
    print(f"LATENCIA: {result['elapsed_ms']:.0f} ms")
    if result["intermediate_steps"]:
        print("\nPASOS:")
        for i, (action, obs) in enumerate(result["intermediate_steps"], 1):
            print(f"  [{i}] tool={action.tool}  args={action.tool_input}")

    print("\n" + "=" * 70)
    print("  ✅ Smoke tests completados")
    print("=" * 70)


if __name__ == "__main__":
    main()
