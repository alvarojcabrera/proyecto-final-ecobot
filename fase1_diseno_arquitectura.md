# Fase 1 — Diseño de la Arquitectura del Agente

> Este documento responde a los cuatro entregables conceptuales de la Fase 1 del Proyecto Final: extensión de la arquitectura RAG, definición de herramientas, selección del marco de agentes y planificación del flujo de trabajo.

---

## 1. Extensión de la arquitectura RAG

En el Taller 2 construimos un sistema RAG cuya función era recuperar contexto (políticas, FAQ, catálogo, políticas de envío) desde una base vectorial y entregárselo a un LLM para generar una respuesta. Esa arquitectura era **monolítica y pasiva**: el LLM solo respondía con texto.

Al introducir un agente, el sistema deja de ser una pipeline lineal y se vuelve un **bucle de razonamiento + acción** donde el LLM puede decidir, en cada turno, qué herramienta invocar. La arquitectura RAG anterior se preserva pero **deja de ser el flujo principal**: ahora es **una herramienta más** que el agente puede llamar cuando juzga necesario.

### Patrón elegido: agente con herramientas (incluye RAG como tool)

```
                ┌────────────────────────────────────┐
                │            Streamlit UI            │
                │       (chat + panel de trazas)     │
                └─────────────────┬──────────────────┘
                                  │ prompt del usuario
                                  ▼
                ┌────────────────────────────────────┐
                │      Agente LangChain (ReAct)      │
                │   LLM: qwen3.5:9b vía Ollama       │
                │   Razonamiento + selección de tool │
                └──┬──────────┬──────────┬──────────┬┘
                   │          │          │          │
            ┌──────▼──┐ ┌─────▼────┐ ┌───▼─────┐ ┌──▼──────────┐
            │ consultar│ │verificar │ │ generar │ │  consultar  │
            │  estado  │ │eligibili-│ │ etiqueta│ │base_conoci- │
            │  pedido  │ │   dad    │ │devolu-  │ │   miento    │
            │          │ │devolución│ │  ción   │ │   (RAG)     │
            └────┬─────┘ └────┬─────┘ └────┬────┘ └──────┬──────┘
                 │            │            │              │
              pedidos    pedidos +     simulación      ChromaDB
              .json      política       de API       (4 documentos
                         .json                       embebidos con
                                                    embeddinggemma)
```

### ¿Por qué RAG como herramienta y no como router de entrada?

Evaluamos las dos alternativas del enunciado:

| Opción | Pros | Contras |
|---|---|---|
| **RAG como tool** (elegida) | El agente decide *cuándo* enriquecer con contexto. Una pregunta como *"genera la etiqueta para ECO-10001"* no gasta una búsqueda vectorial innecesaria. | El agente debe aprender a llamar la tool — depende de la calidad del tool-calling del LLM. |
| RAG como router | Garantiza siempre tener contexto. | Inserta latencia y ruido en cada turno; además, sobre-prompts con contexto irrelevante degradan el razonamiento del agente (problema conocido de *context dilution*). |

Adicionalmente, hacer RAG una tool permite **acotar el alcance de la búsqueda con un argumento** (`pregunta: str`) en lugar de inyectar la query bruta del usuario, lo que mejora la precisión de la recuperación.

---

## 2. Definición de las Herramientas (Tools)

El enunciado exige un **mínimo de dos** tools sin contar el RAG. Implementamos **tres** tools de acción + el RAG (cuatro en total).

### 2.1 `consultar_estado_pedido`

| Atributo | Valor |
|---|---|
| Propósito | Recuperar la información operativa de un pedido (estado, transportadora, fechas, link de rastreo). |
| Entrada | `numero_pedido: str` — formato `ECO-XXXXX`. |
| Salida (éxito) | Diccionario JSON con cliente, productos, estado, fechas, transportadora, número de seguimiento, enlace de rastreo, dirección y total. |
| Salida (error) | `{"error": "pedido_no_encontrado", "numero_pedido": ...}` |
| Fuente | `data/base_datos_pedidos.json` (simula API del WMS / ERP). |
| Manejo de fallas | Captura `numero_pedido` vacío, formato incorrecto y pedido inexistente. |

### 2.2 `verificar_elegibilidad_devolucion`

| Atributo | Valor |
|---|---|
| Propósito | Determinar si una devolución cumple con la política de EcoMarket. |
| Entrada | `numero_pedido: str`, `producto: str`, `motivo: str`. |
| Salida (éxito) | `{"elegible": bool, "categoria": str, "razon": str, "condiciones": str, "dias_desde_compra": int, "dentro_de_plazo": bool, "excepcion_aplicable": bool}` |
| Salida (error) | Mensaje estructurado: pedido inexistente, producto no presente en el pedido, fuera de plazo, categoría no identificable. |
| Fuente | Cruza `base_datos_pedidos.json` (pedido + fecha) con `politica_devoluciones.json` (categoría + plazo + excepciones). |
| Manejo de fallas | Si el motivo sugiere defecto o vencimiento, marca `excepcion_aplicable=true` aunque la categoría no permita devolución (regla de negocio del Taller 1). |

### 2.3 `generar_etiqueta_devolucion`

| Atributo | Valor |
|---|---|
| Propósito | Generar formalmente la etiqueta de envío de retorno para devoluciones aprobadas. |
| Entrada | `numero_pedido: str`, `producto: str`. |
| Salida (éxito) | `{"id_devolucion": "RMA-XXXX", "codigo_etiqueta": "ECO-RET-...", "transportadora": str, "url_etiqueta_pdf": str, "instrucciones": [list[str]], "valido_hasta": "YYYY-MM-DD"}` |
| Salida (error) | Si no se ha verificado elegibilidad previamente o el pedido no existe, se devuelve `{"error": "devolución_no_autorizada", "siguiente_paso": "Ejecutar primero verificar_elegibilidad_devolucion."}` |
| Fuente | **Simulada** (genera IDs determinísticos con UUID4 y devuelve una URL ficticia). En producción llamaría a la API del proveedor logístico. |
| Manejo de fallas | Aplica una "barrera" lógica: si la verificación previa no fue exitosa, no genera la etiqueta. Esto evita que el agente alucine acciones costosas. |

### 2.4 `consultar_base_conocimiento` (RAG)

| Atributo | Valor |
|---|---|
| Propósito | Recuperar y sintetizar información de la base documental de EcoMarket para preguntas generales (políticas, FAQ, envíos, productos). |
| Entrada | `pregunta: str` — la sub-pregunta refinada por el agente. |
| Salida (éxito) | Texto en prosa que sintetiza los 4 chunks más relevantes recuperados de ChromaDB, junto con metadatos de fuente. |
| Salida (error) | Si no hay chunks con score ≥ umbral, devuelve `"No se encontró información relevante en la base de conocimiento."` para que el agente decida cómo continuar. |
| Fuente | ChromaDB local indexada con `embeddinggemma` (Ollama) sobre 4 documentos: política de devoluciones, FAQ, políticas de envío y catálogo de productos. |
| Manejo de fallas | Devuelve umbral bajo o vacío para forzar al agente a admitir desconocimiento en lugar de alucinar. |

---

## 3. Selección del Marco de Agentes: **LangChain**

Evaluamos LangChain vs. LlamaIndex contra cuatro criterios.

| Criterio | LangChain | LlamaIndex |
|---|---|---|
| **Soporte de tool-calling para modelos locales (Ollama)** | `ChatOllama.bind_tools()` con integración nativa, soporta el formato de tools de qwen2.5 y llama 3.1+. Maduro y estable. | Soportado vía `FunctionTool` y `OllamaFunctions`, pero la integración con tool-calling estructurado es más reciente y menos documentada. |
| **Patrón ReAct y agentes preconstruidos** | `create_tool_calling_agent` y `AgentExecutor` son el camino de menor fricción para nuestro caso. Trazas observables vía `verbose=True` y callbacks. | Tiene `ReActAgent` y `FunctionCallingAgent`, pero el control sobre el loop de razonamiento es más opaco. |
| **Integración con RAG (vector store + retriever)** | Ofrece `Chroma` retriever, splitters, loaders y la abstracción `Runnable` que se compone limpiamente con el agente. | Es su fortaleza histórica — ofrece pipelines RAG muy elegantes — pero en este proyecto el RAG es un componente menor (una tool entre cuatro). |
| **Ecosistema y comunidad** | Mayor base de usuarios, más ejemplos en español, mejor cobertura de errores comunes con Ollama. | Comunidad sólida pero menor en agentes con modelos locales. |

**Decisión:** LangChain. La razón decisiva es la **calidad del soporte de tool-calling con Ollama** y la abstracción `AgentExecutor`, que permite implementar el bucle ReAct con manejo de errores y trazas en pocas líneas. LlamaIndex sería superior si el proyecto fuera primordialmente de búsqueda documental, pero aquí el RAG es solo uno de cuatro componentes del agente.

### Modelo LLM: `qwen3.5:9b` (local, vía Ollama)

Justificación:
- **Tool-calling nativo**: la familia Qwen fue entrenada explícitamente para function-calling, a diferencia de Llama 3 base. En benchmarks como BFCL (Berkeley Function-Calling Leaderboard) Qwen supera a Llama 3.1 8B en la categoría *multi-turn function calling*.
- **Tamaño manejable**: 9B parámetros caben en ~6.6 GB, ejecutable en CPU/RAM o GPU modesta sin servicios externos.
- **Soporte de español**: Qwen 3.5 fue entrenado con un mix multilingüe robusto y maneja español con calidad cercana a GPT-3.5.
- **Costo cero y privacidad**: corre 100% local. Ningún dato de cliente sale de la máquina.
- **Fallback disponible**: `qwen3.5:4b` (3.4 GB) está instalado como respaldo para máquinas con poca RAM, manteniendo tool-calling.

### Modelo de Embeddings: `embeddinggemma:latest` (local, vía Ollama)

Justificación:
- **Multilingüe optimizado para RAG**: EmbeddingGemma fue diseñado por Google específicamente para Retrieval, con soporte oficial de 100+ idiomas incluyendo español.
- **Ligero**: 621 MB — corre en CPU con latencia <100ms por chunk.
- **Coherencia con la stack local**: misma infraestructura Ollama que el LLM, sin dependencias adicionales.
- Alternativa considerada: `nomic-embed-text-v2-moe` (también multilingüe, MoE) — descartado por mayor footprint sin ganancia significativa en español para este corpus pequeño.

### Vector Store: **ChromaDB**

Justificación:
- **Embebida**: no requiere servidor (a diferencia de Weaviate o Pinecone). Cabe en una carpeta local persistente.
- **Costo cero**: open-source, sin tier de pago como Pinecone.
- **Integración LangChain de primera clase**: `Chroma.from_documents()` y retriever en una línea.
- Adecuada para el volumen del proyecto: ~4 documentos → ~50-100 chunks. Pinecone solo se justifica a partir de millones de vectores y necesidad de cloud-scale.

---

## 4. Planificación del Flujo de Trabajo

Ver diagrama detallado en [diagrama_flujo.md](diagrama_flujo.md).

### Resumen del flujo de devolución (caso golden path)

1. **Usuario**: *"Quiero devolver el shampoo del pedido ECO-10003, me causó alergia."*
2. **Agente** razona: necesito (a) verificar el pedido, (b) ver elegibilidad, (c) decidir si generar etiqueta.
3. **Agente** llama `consultar_estado_pedido(ECO-10003)` → obtiene cliente, fecha, productos.
4. **Agente** llama `verificar_elegibilidad_devolucion(ECO-10003, "Shampoo sólido de lavanda", "alergia")` → respuesta: `elegible=false` por higiene, pero el motivo (alergia → posible defecto de fórmula) activa `excepcion_aplicable=true` con sugerencia de evidencia fotográfica.
5. **Agente** decide **no** llamar `generar_etiqueta_devolucion` automáticamente porque la excepción requiere validación humana. En su lugar, formatea una respuesta empática que:
   - Explica por qué la categoría no es elegible por defecto.
   - Ofrece la ruta de excepción con instrucciones claras.
   - Sugiere alternativa: cupón de buena voluntad (regla del Taller 1).
6. **Si el caso fuera elegible directo** (ej. botella sin usar): el agente sí encadena `verificar_elegibilidad → generar_etiqueta` y entrega el RMA, código, URL y plazos al cliente.

### Decisión clave del flujo: barrera de seguridad

`generar_etiqueta_devolucion` **rechaza** ejecutarse si no recibe un pedido válido y un producto que esté en ese pedido. Esto previene que el agente, alucinando, emita una etiqueta para una devolución no autorizada. La verificación previa no es una sugerencia, es un *guardrail* duro implementado en la tool.

### Discernimiento del agente: cuándo NO usar herramientas

El prompt del sistema instruye al agente a responder directamente (sin tool) cuando:
- El usuario solo saluda o hace small talk.
- La pregunta es sobre EcoBot mismo ("¿qué puedes hacer?").
- La pregunta es ambigua y necesita aclaración (el agente debe preguntar antes de actuar).

Esto se evalúa en la Fase 2 con un set de prompts de prueba.
