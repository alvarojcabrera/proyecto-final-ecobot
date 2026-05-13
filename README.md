# Proyecto Final — Agente EcoBot para EcoMarket

> Implementación de un **agente de IA con herramientas** para automatizar la atención al cliente de EcoMarket (e-commerce de productos sostenibles), con foco en el proceso de devolución de productos. Extiende la arquitectura RAG de talleres anteriores y se despliega como aplicación web local.

---

## Resumen ejecutivo

EcoBot es un **agente conversacional** construido con LangChain que:

- Razona sobre lo que pide el usuario y decide qué herramienta usar (o ninguna).
- Tiene 4 herramientas: consulta de pedidos, verificación de elegibilidad de devolución, generación de etiquetas y consulta RAG sobre la base de conocimiento.
- Encadena herramientas cuando el caso lo requiere (ej. consultar pedido → verificar elegibilidad → emitir etiqueta).
- Aplica reglas de negocio y *guardrails* duros (no se puede emitir una etiqueta sin verificar primero la elegibilidad).
- Es 100% **local y gratuito**: usa Ollama (`qwen3.5:9b` para LLM, `embeddinggemma` para embeddings) y ChromaDB embebida. Ningún dato sale de la máquina.
- Se expone vía una interfaz Streamlit que muestra las trazas del razonamiento del agente para cada turno.

---

## Stack tecnológico

| Componente | Elección | Justificación breve |
|---|---|---|
| LLM | `qwen3.5:9b` (Ollama) | Tool-calling nativo, buen español, corre local sin GPU |
| Embeddings | `embeddinggemma:latest` (Ollama) | Multilingüe, optimizado para RAG, 621 MB |
| Vector store | ChromaDB | Embebida, sin servidor, integración LangChain directa |
| Marco de agente | LangChain | Soporte maduro de tool-calling con Ollama, AgentExecutor con trazas |
| UI | Streamlit | Componentes nativos de chat + `st.expander` para trazas |

Detalles y comparativas en [fase1_diseno_arquitectura.md](fases/fase1_diseno_arquitectura.md).

---

## Cómo ejecutar

### 0. Pre-requisitos

- **Python 3.10+** (probado con 3.11.3)
- **Ollama** instalado y corriendo (`ollama serve`)
- Modelos descargados:
  ```bash
  ollama pull qwen3.5:9b
  ollama pull embeddinggemma:latest
  ```

### 1. Instalar dependencias

```bash
cd "Proyecto Final"
pip install -r requirements.txt
```

### 2. Indexar la base de conocimiento

Sólo la primera vez, o cuando cambien archivos en `data/`:

```bash
python ingest.py
```

Esto carga los 4 documentos (`politica_devoluciones.json`, `faq_ecomarket.md`, `politicas_envio.md`, `catalogo_productos.json`), los segmenta según su tipo y los indexa en `chroma_db/`.

### 3. Lanzar la aplicación

```bash
streamlit run app.py
```

La app abre en `http://localhost:8501`.

### 4. (Opcional) Smoke tests por consola

Para verificar que todo funciona sin abrir la UI:

```bash
python test_smoke.py         # Prueba RAG + cada tool + un turno de agente
python test_agent_flows.py   # Prueba 4 flujos end-to-end del agente
```

Los smoke tests también sirven como documentación viva del comportamiento esperado del agente.

---

## Estructura del repositorio

```
proyecto-final-ecobot/
├── README.md                          ← este archivo
├── requirements.txt
├── .gitignore
│
├── app.py                             ← UI Streamlit (Fase 4)
├── ingest.py                          ← indexa documentos → ChromaDB
├── test_smoke.py                      ← smoke test de tools + RAG
├── test_agent_flows.py                ← smoke test de 4 flujos del agente
│
├── fases/                             ← 📄 documentación textual de las 4 fases
│   ├── fase1_diseno_arquitectura.md   ← decisiones de diseño + justificación
│   ├── fase2_implementacion.md        ← cómo se conecta el código + casos de prueba
│   ├── fase3_analisis_critico.md      ← ética, seguridad, observabilidad, mejoras
│   ├── fase4_despliegue.md            ← UI, demo, limitaciones
│   └── diagrama_flujo.md              ← diagramas Mermaid (renderiza en GitHub)
│
├── enunciados/                        ← 📋 PDFs originales del curso
│   ├── Proyecto Final.pdf
│   └── Taller 2.pdf
│
├── src/                               ← 💻 código del agente (Fase 2)
│   ├── config.py                      ← rutas, modelos, hiperparámetros
│   ├── logger.py                      ← logging estructurado JSONL
│   ├── rag.py                         ← cadena de recuperación sobre ChromaDB
│   ├── tools.py                       ← definición de las 4 herramientas
│   └── agent.py                       ← inicialización del AgentExecutor
│
├── data/                              ← 📚 base de conocimiento
│   ├── politica_devoluciones.json     (reutilizada del Taller 1)
│   ├── base_datos_pedidos.json        (reutilizada del Taller 1)
│   ├── faq_ecomarket.md               (nuevo)
│   ├── politicas_envio.md             (nuevo)
│   └── catalogo_productos.json        (nuevo)
│
├── chroma_db/                         (generado por ingest.py — no versionar)
└── logs/agent_actions.jsonl           (generado en runtime — no versionar)
```

---

## Las 4 herramientas del agente

| Tool | Propósito | Fuente |
|---|---|---|
| `consultar_estado_pedido(numero_pedido)` | Devuelve estado, transportadora, fechas y tracking. | `base_datos_pedidos.json` |
| `verificar_elegibilidad_devolucion(numero_pedido, producto, motivo)` | Cruza pedido con política. Detecta excepciones (defectos, alergias, vencimiento). | `base_datos_pedidos.json` + `politica_devoluciones.json` |
| `generar_etiqueta_devolucion(numero_pedido, producto)` | **Guardrail**: sólo procesa devoluciones previamente aprobadas. Emite RMA, URL de etiqueta, instrucciones. | Simulación in-memory |
| `consultar_base_conocimiento(pregunta)` | Búsqueda semántica en ChromaDB. Devuelve chunks con fuente y score. | 4 documentos indexados |

Diseño detallado en [fase1_diseno_arquitectura.md](fases/fase1_diseno_arquitectura.md). Implementación en [src/tools.py](src/tools.py).

---

## Casos de prueba

Los 10 prompts del set de evaluación están documentados en la sección 5 de [fase2_implementacion.md](fases/fase2_implementacion.md). Cubren:

- Tool simple (consulta de pedido).
- Tools encadenadas (devolución end-to-end).
- Decisión condicional con excepción (higiene + alergia).
- RAG (preguntas generales).
- Respuesta directa sin tools (saludos, capacidades).
- Recuperación de errores (pedido no encontrado).
- Guardrail (intento de saltarse la verificación de elegibilidad).

Los 7 más representativos están como botones en la sidebar de la app.

---

## Mapa de cumplimiento de la rúbrica

| Rubrica | Dónde se evidencia |
|---|---|
| **1. Diseño y herramientas (1 pt)** | [fase1_diseno_arquitectura.md](fases/fase1_diseno_arquitectura.md) + [diagrama_flujo.md](fases/diagrama_flujo.md) |
| **2. Implementación de agente y conexión (2 pt)** | [src/](src/) + [fase2_implementacion.md](fases/fase2_implementacion.md). Manejo robusto de éxito/error en cada tool. |
| **3. Análisis crítico (1 pt)** | [fase3_analisis_critico.md](fases/fase3_analisis_critico.md) — 6 escenarios de riesgo con mitigaciones, propuesta de observabilidad con Prometheus/Grafana, 5 propuestas de mejora. |
| **4. Despliegue funcional (1 pt)** | [app.py](app.py) + [fase4_despliegue.md](fases/fase4_despliegue.md). Streamlit con chat, sidebar, trazas plegables y prompts de prueba. |

---

## Observabilidad

Cada turno deja una traza JSONL en `logs/agent_actions.jsonl`. Para inspeccionar:

```bash
# Última sesión
tail -n 50 logs/agent_actions.jsonl | jq .

# Por sesión específica
jq 'select(.session_id == "sess-XXXXXX")' logs/agent_actions.jsonl

# Errores
jq 'select(.error != null)' logs/agent_actions.jsonl
```

Propuesta de stack productivo (Prometheus + Loki + Jaeger + Grafana) en [fase3_analisis_critico.md](fases/fase3_analisis_critico.md).

---

## Variables de entorno (opcional)

| Variable | Default | Descripción |
|---|---|---|
| `ECOBOT_LLM_MODEL` | `qwen3.5:9b` | Modelo de LLM en Ollama |
| `ECOBOT_EMBED_MODEL` | `embeddinggemma:latest` | Modelo de embeddings |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | URL del servidor Ollama |

Para usar el modelo más liviano (3.4 GB en lugar de 6.6 GB):

```bash
export ECOBOT_LLM_MODEL=qwen3.5:4b
streamlit run app.py
```

---

## Autores

Estudiantes: **Álvaro José Cabrera Lozano** · **Claudia Lorena Aragón** — Curso de Inteligencia Artificial Generativa.
Proyecto final entregado en mayo de 2026.
