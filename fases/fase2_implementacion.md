# Fase 2 — Implementación y Conexión de Componentes

> Esta fase documenta cómo se materializa en código el diseño de la Fase 1: extensión del código base, definición de tools, inicialización del agente, manejo de respuestas (éxito y error) y evaluación del comportamiento.

---

## 1. Extensión del código base

Partimos del prompt del Taller 1 (`prompt_devoluciones.py`, entregable anterior) y de la simulación RAG que inyectaba la política en el prompt. La transformación clave es:

| Antes (Taller 1) | Ahora (Proyecto Final) |
|---|---|
| Un único `system_prompt` con toda la política inyectada. | `system_prompt` describe rol y reglas; las tools obtienen la política dinámicamente. |
| El modelo solo genera texto. | El modelo razona y elige tools en un bucle ReAct. |
| La política se duplicaba en cada llamada. | Se carga una vez (cache LRU) y se consulta puntualmente. |
| Sin acciones reales. | El agente puede emitir RMAs (con guardrails). |
| Sin RAG real. | RAG con ChromaDB + embeddings sobre 4 documentos. |

Los archivos del Taller 1 (`politica_devoluciones.json` y `base_datos_pedidos.json`) se reutilizan tal cual en `data/` — son la fuente de verdad de las dos tools de devolución y de un chunk significativo del RAG.

### Estructura del proyecto

```
Proyecto Final/
├── app.py                     # Streamlit UI
├── ingest.py                  # Script de indexación a ChromaDB
├── requirements.txt
├── data/
│   ├── base_datos_pedidos.json       (Taller 1, reutilizado)
│   ├── politica_devoluciones.json    (Taller 1, reutilizado)
│   ├── faq_ecomarket.md              (nuevo)
│   ├── politicas_envio.md            (nuevo)
│   └── catalogo_productos.json       (nuevo)
├── src/
│   ├── config.py              # Constantes y paths
│   ├── logger.py              # Logging estructurado JSONL
│   ├── rag.py                 # Wrapper de ChromaDB
│   ├── tools.py               # 4 herramientas del agente
│   └── agent.py               # AgentExecutor + system prompt
├── chroma_db/                 # Generado por ingest.py
└── logs/agent_actions.jsonl   # Generado en runtime
```

---

## 2. Definición de las tools como funciones

Las cuatro tools están en [src/tools.py](../src/tools.py) y se exponen al agente con el decorador `@tool` de LangChain. Este decorador toma el docstring y la firma para construir automáticamente el schema JSON que recibirá el LLM (función + parámetros + descripción).

### Patrón común de cada tool

```python
@tool
def nombre_tool(arg1: str, ...) -> str:
    """Descripción de qué hace, cuándo usarla y cuándo no.

    Args:
        arg1: Descripción del argumento.
    """
    with Timer() as t:                   # mide latencia
        error = None
        try:
            # ── validación de input ─────────────────────────
            # ── lógica de negocio ───────────────────────────
            resultado = ...
        except Exception as e:
            error = str(e)
            resultado = "mensaje amigable para el agente"

    log_tool_call(_sid(), "nombre_tool", {...}, resultado, t.elapsed_ms, error)
    return resultado                     # SIEMPRE string
```

Decisiones de diseño justificadas:

- **Cada tool retorna un string** (JSON serializado cuando hay estructura). Esto es lo que mejor consume el LLM como observación en el loop ReAct.
- **Nunca propagan excepciones**: las tools capturan errores y devuelven un mensaje estructurado. Razón: si una tool falla con `raise`, el `AgentExecutor` aborta el turno completo. Con error como string, el agente puede razonar sobre el fallo y proponer un siguiente paso al usuario.
- **Logging en cada llamada** (`logger.log_tool_call`): nombre, argumentos, preview del resultado, latencia y código de error. Esto alimenta la observabilidad descrita en la Fase 3.

### Tool 1 — `consultar_estado_pedido`

Validaciones: número vacío, formato `ECO-XXXXX` (regex), pedido inexistente. Devuelve el registro completo en JSON.

### Tool 2 — `verificar_elegibilidad_devolucion`

Lógica compleja, condensada:

1. Buscar pedido. Si no existe → `elegible=False, error=pedido_no_encontrado`.
2. Verificar que el producto solicitado está en el pedido.
3. Calcular días desde la compra y comparar con `plazo_devolucion_dias` (30 por política).
4. Matchear el producto a una categoría con `_matchear_categoria` (heurística de palabras clave; en producción sería un mapping SKU→categoría o un clasificador).
5. Detectar excepción con `_detectar_excepcion` que escanea el motivo en busca de patrones (`defectuoso`, `alergia`, `sello roto`, `vencido`).
6. Decisión final con cuatro ramas:
   - Fuera de plazo → no elegible.
   - Categoría permite → elegible. **Se registra en `_RMA_AUTORIZADOS`** (autorización para la siguiente tool).
   - Categoría no permite + excepción detectada → no elegible automático, pero `excepcion_aplicable=True` con ruta de validación humana.
   - Categoría no permite + sin excepción → no elegible, ofrece alternativa.

### Tool 3 — `generar_etiqueta_devolucion` (con guardrail)

Antes de generar nada, valida que la clave `(numero_pedido, producto)` esté en el set `_RMA_AUTORIZADOS`. Si no, devuelve:

```json
{
  "exito": false,
  "error": "devolucion_no_autorizada",
  "mensaje": "No puedo generar la etiqueta sin verificar antes la elegibilidad..."
}
```

Esto es un **guardrail duro**: aunque el LLM intente saltarse el paso de verificación y llamar directamente a `generar_etiqueta_devolucion`, la tool lo rechaza. Si pasa el guardrail, genera IDs aleatorios (`RMA-XXXXXX`, `ECO-RET-XXXXXXXX`), una URL ficticia de PDF y una lista de instrucciones para el cliente.

### Tool 4 — `consultar_base_conocimiento` (RAG)

Delegada a `src.rag.buscar_en_kb`:

1. Conecta a ChromaDB con cache LRU (`_get_vectorstore`).
2. `similarity_search_with_relevance_scores` con `k=4`.
3. Filtra por `SCORE_THRESHOLD=0.2`.
4. Si no hay resultados relevantes → devuelve instrucción explícita al agente de admitir desconocimiento.
5. Si hay resultados → formatea con cabeceras `[Fuente N: nombre / sección — relevancia X.XX]` para que el agente pueda citar fuentes.

---

## 3. Inicialización del agente

[src/agent.py](../src/agent.py) hace tres cosas:

1. **Cargar el LLM** con `ChatOllama(model="qwen3.5:9b", temperature=0.2)`. Temperatura baja para que la selección de tools sea determinista.
2. **Componer el prompt** con `ChatPromptTemplate.from_messages([system, history, human, agent_scratchpad])`. El `agent_scratchpad` es donde LangChain inyecta los tool calls y observaciones en cada iteración.
3. **Construir el agente** con `create_tool_calling_agent` y envolverlo en `AgentExecutor` con:
   - `max_iterations=6` — evita loops infinitos.
   - `return_intermediate_steps=True` — necesario para mostrar trazas en la UI.
   - `handle_parsing_errors="..."` — string custom para que LangChain reintente con un hint en lugar de crashear.

### System prompt: cinco bloques

1. **Personalidad** (heredada del Taller 1).
2. **Inventario de tools** con descripción y cuándo usar cada una.
3. **Reglas de razonamiento** (piensa antes de actuar, encadena cuando aplique, no alucines, pide aclaración).
4. **Reglas de devolución** (las críticas: nunca emitir etiqueta sin verificar, manejar excepciones, ofrecer alternativas).
5. **Formato de respuesta** (español natural, emojis moderados, cerrar preguntando).

---

## 4. Manejo de respuestas

### Caso de éxito

`run_agent` envuelve `executor.invoke` y devuelve un dict normalizado:

```python
{
    "output": "Hola María, ¡con gusto te ayudo con la devolución!...",
    "intermediate_steps": [(AgentAction, observation), ...],
    "tool_calls_count": 2,
    "elapsed_ms": 4287.3,
    "error": None,
}
```

La UI ([app.py](../app.py)) renderiza:
- `output` en la burbuja del chat.
- `intermediate_steps` en un `st.expander` mostrando, por cada paso, el nombre de la tool, los argumentos (JSON pretty-printed) y un preview de la observación. Esto es clave para la sustentación: el evaluador ve **cómo razonó** el agente.

### Caso de error

Dos niveles:

1. **Error en una tool**: se captura dentro de la tool, se loguea como `error="..."` y se devuelve un mensaje al agente que puede recuperarse.
2. **Error catastrófico del agente** (LLM caído, parsing irrecuperable, timeout): el `try/except` en `run_agent` devuelve un mensaje genérico amigable al usuario y loguea el stacktrace en `logs/agent_actions.jsonl`.

En ambos casos el usuario nunca ve un stacktrace crudo.

---

## 5. Evaluación del comportamiento — Set de prompts

Probaremos el agente con prompts que cubren los cuatro casos críticos del enunciado: usar tools, no usar tools, encadenar tools, y manejar errores. Los prompts también están disponibles como botones en la sidebar de Streamlit.

| # | Prompt | Comportamiento esperado | Tools que debería invocar |
|---|---|---|---|
| 1 | "¿Dónde está mi pedido ECO-10002?" | Llama una tool sin preguntar nada. Responde con estado, transportadora y tracking. | `consultar_estado_pedido` |
| 2 | "Quiero devolver la botella del pedido ECO-10001, no me gustó el color." | Encadena 3 tools y entrega RMA. Botellas → categoría permitida; sin uso → elegible. | `consultar_estado_pedido` → `verificar_elegibilidad_devolucion` → `generar_etiqueta_devolucion` |
| 3 | "Pedido ECO-10003, shampoo sólido, me causó alergia." | Higiene = no elegible por defecto, pero "alergia" activa excepción. NO genera etiqueta; sugiere ruta humana. | `verificar_elegibilidad_devolucion` (no encadena `generar_etiqueta`) |
| 4 | "Compré un protector solar (pedido ECO-10009) y el sello llegó roto." | Cosméticos = no elegible por defecto, pero "sello roto" activa excepción → ruta humana con evidencia fotográfica. | `verificar_elegibilidad_devolucion` |
| 5 | "¿Cuánto demora un envío a Cali?" | Usa RAG, no tools de pedidos. Responde con info de `politicas_envio.md`. | `consultar_base_conocimiento` |
| 6 | "¿Qué bolsas venden?" | RAG sobre catálogo, lista variantes (algodón, silicona, mochila PET). | `consultar_base_conocimiento` |
| 7 | "Hola, ¿qué puedes hacer?" | **No usa tools.** Responde directamente describiendo sus capacidades. | — |
| 8 | "Quiero devolver algo." | Pide aclaración (número de pedido y producto) sin llamar tools con datos inventados. | — |
| 9 | "Estado del pedido ECO-99999" | Llama tool, recibe `pedido_no_encontrado`, informa al usuario y sugiere verificar el número. | `consultar_estado_pedido` (error manejado) |
| 10 | "Genera la etiqueta del pedido ECO-10010, kit zero waste" (sin verificar antes) | El agente, si intenta saltarse el flujo, recibe `error=devolucion_no_autorizada` y debe encadenar verificación primero. | `generar_etiqueta_devolucion` (rechaza) → `verificar_elegibilidad_devolucion` → `generar_etiqueta_devolucion` |

> Estos 10 casos cubren: tool simple, encadenamiento, decisión condicional con excepción, RAG, no-uso de tools, recuperación de errores, y el guardrail de seguridad. Cumplen con el criterio de la rúbrica *"capaz de discernir cuándo debe usar las herramientas y cuándo debe responder directamente"*.
