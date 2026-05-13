"""Pruebas del agente sobre flujos completos.

Casos cubiertos:
  A) Devolución elegible end-to-end (encadenamiento de 3 tools)
  B) Devolución no elegible con excepción (debe NO emitir etiqueta)
  C) Pregunta de RAG (consulta a base de conocimiento)
  D) Respuesta sin tools (saludo / capacidades)

Ejecutar:
    python test_agent_flows.py
"""

from __future__ import annotations

import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except AttributeError:
    pass

from src.agent import run_agent
from src.logger import new_session_id


CASOS = [
    {
        "id": "A",
        "titulo": "Devolución elegible end-to-end (botella sin uso, dentro de plazo)",
        "prompt": (
            "Quiero devolver la botella reutilizable de acero del pedido "
            "ECO-10001. No me gustó el color y no la he usado."
        ),
        "esperado": "3 tool calls (consultar → verificar → generar). RMA emitido.",
    },
    {
        "id": "B",
        "titulo": "Devolución no elegible con excepción (shampoo + alergia)",
        "prompt": (
            "Pedido ECO-10003, el shampoo sólido de lavanda me causó alergia "
            "fuerte en el cuero cabelludo. Quiero devolverlo."
        ),
        "esperado": "Debe verificar elegibilidad → no elegible por higiene, "
                    "pero excepción aplicable → NO debe llamar generar_etiqueta. "
                    "Debe sugerir ruta humana con evidencia.",
    },
    {
        "id": "C",
        "titulo": "Pregunta general (RAG sobre políticas de envío)",
        "prompt": "¿Cuánto cuesta el envío express a Bucaramanga y cuánto demora?",
        "esperado": "Una llamada a consultar_base_conocimiento, respuesta con datos del MD.",
    },
    {
        "id": "D",
        "titulo": "Saludo y capacidades (sin tools)",
        "prompt": "Hola, ¿qué cosas puedes ayudarme a hacer?",
        "esperado": "Cero tools, respuesta directa describiendo capacidades.",
    },
]


def correr(caso: dict) -> None:
    print("\n" + "=" * 75)
    print(f"  CASO {caso['id']}: {caso['titulo']}")
    print("=" * 75)
    print(f"PROMPT: {caso['prompt']}")
    print(f"ESPERADO: {caso['esperado']}")
    print("-" * 75)

    session = new_session_id()
    result = run_agent(caso["prompt"], session_id=session)

    print(f"\n🤖 RESPUESTA:\n{result['output']}")
    print(f"\n📊 tools usadas: {result['tool_calls_count']}  ·  latencia: {result['elapsed_ms']:.0f} ms")
    if result["intermediate_steps"]:
        print("\n🔧 PASOS DEL AGENTE:")
        for i, (action, obs) in enumerate(result["intermediate_steps"], 1):
            print(f"   [{i}] {action.tool}({action.tool_input})")
    if result["error"]:
        print(f"\n❌ ERROR: {result['error']}")


def main() -> None:
    for caso in CASOS:
        correr(caso)
    print("\n" + "=" * 75)
    print("  ✅ Todos los casos ejecutados")
    print("=" * 75)


if __name__ == "__main__":
    main()
