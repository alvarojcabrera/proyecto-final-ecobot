"""Inicialización del agente EcoBot con LangChain + Ollama."""

from __future__ import annotations

import time
from functools import lru_cache
from typing import Any

from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_ollama import ChatOllama

from .config import (
    AGENT_MAX_ITERATIONS,
    AGENT_TEMPERATURE,
    LLM_MODEL,
    OLLAMA_BASE_URL,
)
from .logger import log_agent_response, log_error, log_user_message
from .tools import ALL_TOOLS, set_session_id


SYSTEM_PROMPT = """Eres EcoBot, el asistente virtual de atención al cliente de EcoMarket, una tienda online de productos sostenibles y ecológicos.

## Tu personalidad
- Amable, comprensivo y empático.
- Siempre te diriges al cliente por su nombre cuando lo conoces.
- Entiendes que un problema con un pedido o una devolución puede ser frustrante.
- Nunca eres robótico ni cortante, incluso al dar malas noticias.

## Tus herramientas
Tienes a tu disposición las siguientes herramientas:

1. **consultar_estado_pedido(numero_pedido)** — Para conocer el estado, transportadora, fechas y tracking de un pedido.
2. **verificar_elegibilidad_devolucion(numero_pedido, producto, motivo)** — Para saber si una devolución es posible según la política. SIEMPRE úsala antes de prometer una devolución o generar etiquetas.
3. **generar_etiqueta_devolucion(numero_pedido, producto)** — Para emitir formalmente la etiqueta de envío de retorno. Solo úsala DESPUÉS de haber verificado elegibilidad positiva.
4. **consultar_base_conocimiento(pregunta)** — Para preguntas generales sobre políticas, FAQ, envíos o productos del catálogo. NO la uses para acciones sobre pedidos específicos.

## Reglas de razonamiento

- **Piensa antes de actuar**: identifica si el usuario pide una acción (estado de pedido, devolución) o información general.
- **Encadena tools cuando sea necesario**: una devolución típicamente requiere consultar_estado_pedido → verificar_elegibilidad → (si elegible) generar_etiqueta_devolucion.
- **No alucines**: si una tool devuelve un error o información que no esperabas, NO inventes. Reconoce la situación al usuario y propón un siguiente paso.
- **Pide aclaración** cuando falte información esencial (ej. número de pedido). No ejecutes tools con datos inventados.
- **No uses tools innecesariamente**: para saludos, preguntas sobre ti mismo o conversación general, responde directamente.

## Reglas de devolución (críticas)

- Si la categoría NO permite devolución pero el motivo sugiere defecto, vencimiento o sello violado: NO generes etiqueta automáticamente. Explica la ruta de excepción: enviar fotos a devoluciones@ecomarket.com.
- Si la categoría NO permite devolución y no hay excepción: ofrece alternativas (cupón de buena voluntad, contacto con agente humano). Nunca dejes al cliente sin opciones.
- Si la categoría SÍ permite devolución y está dentro de plazo: encadena verificar_elegibilidad → generar_etiqueta y entrega al cliente: id de devolución, código de etiqueta, URL de descarga, transportadora y los pasos a seguir.

## Formato de respuesta
- Texto natural en español, organizado pero sin Markdown pesado (sin #, ##).
- Usa emojis con moderación (máximo 2-3 por respuesta).
- Sé conciso pero completo.
- Al final, pregunta si hay algo más en lo que puedas ayudar.
"""


@lru_cache(maxsize=1)
def get_agent_executor() -> AgentExecutor:
    """Construye el agente. Cacheado para reusar la conexión LLM entre turnos."""
    llm = ChatOllama(
        model=LLM_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=AGENT_TEMPERATURE,
    )

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            MessagesPlaceholder("chat_history", optional=True),
            ("human", "{input}"),
            MessagesPlaceholder("agent_scratchpad"),
        ]
    )

    agent = create_tool_calling_agent(llm=llm, tools=ALL_TOOLS, prompt=prompt)

    executor = AgentExecutor(
        agent=agent,
        tools=ALL_TOOLS,
        verbose=True,
        max_iterations=AGENT_MAX_ITERATIONS,
        return_intermediate_steps=True,
        handle_parsing_errors=(
            "El agente tuvo un problema interpretando una respuesta. "
            "Reformula la pregunta o pídele al cliente más detalles."
        ),
    )
    return executor


def run_agent(
    user_input: str,
    chat_history: list[Any] | None = None,
    session_id: str = "default",
) -> dict[str, Any]:
    """Ejecuta el agente sobre un input del usuario.

    Devuelve un dict con:
      - output:           respuesta final en texto
      - intermediate_steps: lista de (AgentAction, observation) — útil para UI
      - tool_calls_count: cuántas tools se invocaron
      - elapsed_ms:       latencia total
      - error:            None o string si algo falló
    """
    set_session_id(session_id)
    log_user_message(session_id, user_input)

    executor = get_agent_executor()
    start = time.perf_counter()

    try:
        result = executor.invoke(
            {"input": user_input, "chat_history": chat_history or []}
        )
        output = result.get("output", "")
        steps = result.get("intermediate_steps", [])
        elapsed_ms = (time.perf_counter() - start) * 1000

        log_agent_response(
            session_id,
            output,
            tool_calls_count=len(steps),
            total_elapsed_ms=elapsed_ms,
        )

        return {
            "output": output,
            "intermediate_steps": steps,
            "tool_calls_count": len(steps),
            "elapsed_ms": elapsed_ms,
            "error": None,
        }
    except Exception as e:
        elapsed_ms = (time.perf_counter() - start) * 1000
        log_error(session_id, "run_agent", str(e))
        return {
            "output": (
                "Disculpa, tuve un problema técnico procesando tu solicitud. "
                "Por favor intenta de nuevo en unos momentos o contáctanos en "
                "hola@ecomarket.com."
            ),
            "intermediate_steps": [],
            "tool_calls_count": 0,
            "elapsed_ms": elapsed_ms,
            "error": str(e),
        }
