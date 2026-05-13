# Fase 4 — Despliegue de la Aplicación

> Empaquetado y exposición del agente a través de una interfaz web. Justificación de la herramienta elegida, descripción de la interfaz y plan de demostración funcional.

---

## 1. Selección de la herramienta: **Streamlit**

Evaluamos las dos opciones del enunciado (Streamlit y Gradio) sobre cinco criterios relevantes para este proyecto.

| Criterio | Streamlit | Gradio |
|---|---|---|
| **Componente nativo de chat** | `st.chat_message` + `st.chat_input` con UX pulida y `st.session_state` para persistir el historial. | `gr.ChatInterface` orientado a Q&A; menos control sobre la disposición del layout. |
| **Mostrar trazas del agente** | `st.expander` permite plegar/desplegar el desglose de tool calls por turno sin saturar el chat. | Posible vía `gr.Accordion`, pero menos pulido. |
| **Estado entre turnos** | `st.session_state` es el patrón nativo; persiste `chat_history`, `session_id`, mensajes con sus steps asociados. | `gr.State()` funciona pero requiere más boilerplate. |
| **Botones de prompts de prueba** | `st.button` en la sidebar con `st.rerun()` permite inyectar prompts canónicos para la sustentación. | Posible vía `gr.Examples`, pero menos flexible para inyectar al chat con un click. |
| **Curva de aprendizaje y debugging** | Hot reload nativo, debugging directo en consola con stdout, comunidad amplia. | También sencillo, pero el modelo declarativo de Gradio puede dificultar custom flows. |

**Decisión: Streamlit.** El factor decisivo es **mostrar las trazas del agente** de forma plegable junto al mensaje del bot. Para la sustentación esto es crítico: el evaluador puede ver, en cada respuesta, exactamente qué tools se llamaron y con qué argumentos. Gradio puede hacerlo, pero con más fricción.

Adicionalmente, Streamlit tiene mejor soporte de **sidebar persistente** para los controles (nueva conversación, prompts de prueba, info del stack), lo que se traduce en una UI más profesional sin esfuerzo extra.

---

## 2. Implementación de la Interfaz

[app.py](../app.py) — 100 líneas, sin dependencias adicionales más allá de Streamlit y los módulos del proyecto. Tres bloques:

### 2.1 Configuración y estado

```python
st.set_page_config(page_title="EcoBot — Asistente EcoMarket", page_icon="🌿", layout="wide")

if "session_id" not in st.session_state:
    st.session_state.session_id = new_session_id()
if "messages" not in st.session_state:
    st.session_state.messages = []
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []   # formato LangChain (HumanMessage, AIMessage)
```

Dos historiales paralelos:
- `messages`: para renderizar en la UI (incluye los steps de cada respuesta).
- `chat_history`: para pasar al agente como contexto en cada nuevo turno (mensajes LangChain `HumanMessage`/`AIMessage`).

### 2.2 Sidebar

- **Identidad del bot** y descripción.
- **Stack** (LLM, embeddings, vector DB, marco, modo).
- **ID de sesión** visible (para correlacionar con los logs).
- **Botón "Nueva conversación"** que regenera session_id y limpia historiales.
- **Prompts de prueba**: 7 botones con casos típicos (cubren los 10 del set de evaluación de la Fase 2).

### 2.3 Área principal de chat

- **Renderizado del historial**: cada mensaje en su `st.chat_message`. Si es del asistente y tiene `steps`, un `st.expander` plegable muestra cada tool call con su nombre, args (JSON) y observación (code block).
- **Toma de input**: `st.chat_input` para texto libre, o `st.session_state.pending_prompt` cuando el usuario hace click en un sample button.
- **Ejecución del agente**: `with st.spinner("EcoBot está pensando…")` da feedback visual mientras corre.
- **Manejo de errores**: si `run_agent` devuelve `error`, se muestra `st.error(...)` además del mensaje amigable. El usuario nunca ve un stacktrace.

### Capturas de pantalla esperadas (para la sustentación)

1. **Pantalla inicial**: sidebar visible con stack, área de chat vacía con placeholder.
2. **Turno simple** (prompt "¿Dónde está mi pedido ECO-10002?"): respuesta del bot + expander con 1 tool call mostrando `consultar_estado_pedido`.
3. **Turno encadenado** (prompt de devolución elegible ECO-10001): expander con 3 tool calls (consultar → verificar → generar etiqueta).
4. **Turno con excepción** (prompt ECO-10003 alergia): respuesta empática con explicación de ruta humana; expander muestra que el agente conscientemente no llamó `generar_etiqueta`.
5. **Turno sin tools** (prompt "¿Qué puedes hacer?"): respuesta directa, sin expander de tools.

---

## 3. Demostración Funcional (extremo a extremo)

### Pre-requisitos en la máquina

- Python 3.11 (verificado: `python --version` → 3.11.3)
- Ollama corriendo (`ollama serve` en background)
- Modelos descargados: `qwen3.5:9b`, `embeddinggemma:latest`

### Pasos para correr la app desde cero

```bash
# 1. Instalar dependencias
pip install -r requirements.txt

# 2. Indexar la base de conocimiento (sólo la primera vez o tras cambios en data/)
python ingest.py

# 3. Lanzar la app
streamlit run app.py
```

La app abre en `http://localhost:8501`.

### Guión de la sustentación (≈ 10 min)

| Tiempo | Acción | Qué evaluar |
|---|---|---|
| 0–1' | Mostrar estructura del repo y arquitectura (`fase1_diseno_arquitectura.md` + diagrama). | Diseño claro. |
| 1–2' | Mostrar `src/tools.py` y explicar las 4 tools, especialmente el guardrail en `generar_etiqueta_devolucion`. | Implementación robusta. |
| 2–3' | Abrir la app. Mostrar sidebar con stack y session_id. | UI funcional. |
| 3–4' | **Prompt 1** (consulta de pedido): "¿Dónde está mi pedido ECO-10002?". Expandir trazas y mostrar el tool call único. | Discernimiento + tool use. |
| 4–5'30" | **Prompt 2** (devolución elegible end-to-end): "Quiero devolver la botella del pedido ECO-10001, no me gustó el color". Expandir trazas y mostrar los 3 tool calls encadenados, incluyendo RMA generado. | Encadenamiento + generación de etiqueta. |
| 5'30"–7' | **Prompt 3** (devolución con excepción): "Pedido ECO-10003, shampoo, me causó alergia". Mostrar cómo el agente reconoce la excepción y NO llama `generar_etiqueta` — sugiere ruta humana. | Manejo de casos especiales + ética. |
| 7–8' | **Prompt 4** (RAG): "¿Cuánto demora un envío a Cali?". Mostrar que el agente eligió la tool RAG y cómo cita la fuente. | RAG integrado + sin alucinación. |
| 8–8'30" | **Prompt 5** (sin tools): "Hola, ¿qué puedes hacer?". Mostrar que no hay expander de tools. | Discernimiento de cuándo NO usar tools. |
| 8'30"–9'30" | Mostrar `logs/agent_actions.jsonl` con `jq` o un cat — los eventos quedaron registrados. Explicar la propuesta de monitoreo (Fase 3). | Observabilidad. |
| 9'30"–10' | Mencionar mejoras propuestas (Fase 3): agente de reemplazo, CRM, multi-agente. | Visión a futuro. |

### Plan B (si Ollama no responde durante la demo)

- Mostrar capturas previas del expander con tool calls.
- Mostrar logs JSONL de una corrida anterior.
- Explicar el modo degradado: `run_agent` captura la excepción y devuelve un mensaje amigable con canal alternativo. El cliente nunca se queda sin respuesta.

---

## 4. Limitaciones de la implementación

| Limitación | Impacto | Mitigación / siguiente paso |
|---|---|---|
| LLM local (Qwen 3.5 9B) puede tener menor calidad de tool-calling que GPT-4. | Ocasionalmente el agente olvida encadenar o pasa argumentos incompletos. | El system prompt es explícito sobre encadenamiento; en producción, opcional switch a OpenAI con `ECOBOT_LLM_MODEL=gpt-4o-mini`. |
| Heurística de matching producto→categoría basada en palabras clave. | Productos nuevos con nombres atípicos pueden no clasificarse. | Tabla SKU→categoría en el catálogo + clasificador de texto en caso de fallo. |
| ChromaDB embebida no escala más allá de millones de chunks. | OK para EcoMarket actual (<100 chunks); inadecuado a 1M+. | Migración a Pinecone o Weaviate con la misma interfaz de LangChain. |
| Tool `generar_etiqueta_devolucion` es simulada. | No emite etiquetas reales; los IDs son ficticios. | Integrar API real de Servientrega / Coordinadora cuando exista contrato comercial. |
| Sin autenticación de usuario. | El agente confía en quien le hable. | Capa de auth + extracción de `customer_id` de la sesión antes de llamar tools. |
| Logs en disco local (JSONL). | No agregables ni queryables fácilmente a escala. | Stack ELK / Loki en producción. |

Estas limitaciones están documentadas y son **conscientes** — el proyecto es un prototipo funcional, no un sistema productivo. La arquitectura está diseñada para que cada limitación tenga un camino de upgrade claro sin rediseño.
