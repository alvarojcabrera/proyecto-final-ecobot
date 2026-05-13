# Diagrama de Flujo — Agente EcoBot

Diagramas Mermaid. Se renderizan automáticamente en GitHub.

---

## 1. Arquitectura general

```mermaid
flowchart TB
    User([Usuario])
    UI[Streamlit UI<br/>app.py]
    Agent{{Agente LangChain<br/>create_tool_calling_agent<br/>LLM: qwen3.5:9b}}
    T1[Tool: consultar_estado_pedido]
    T2[Tool: verificar_elegibilidad_devolucion]
    T3[Tool: generar_etiqueta_devolucion]
    T4[Tool RAG: consultar_base_conocimiento]
    DB1[(base_datos_pedidos.json)]
    DB2[(politica_devoluciones.json)]
    DB3[(ChromaDB<br/>4 documentos<br/>embeddinggemma)]
    Log[(logs/agent_actions.jsonl)]

    User -->|prompt| UI
    UI -->|invoke| Agent
    Agent -->|razona y decide tool| T1
    Agent --> T2
    Agent --> T3
    Agent --> T4
    T1 --> DB1
    T2 --> DB1
    T2 --> DB2
    T3 -->|guardrail<br/>solo si elegible| DB1
    T4 --> DB3
    Agent -.callback.-> Log
    T1 -.evento.-> Log
    T2 -.evento.-> Log
    T3 -.evento.-> Log
    T4 -.evento.-> Log
    Agent -->|respuesta + trazas| UI
    UI -->|chat + panel| User
```

---

## 2. Flujo de devolución (caso completo)

```mermaid
flowchart TD
    Start([Usuario solicita devolución])
    Parse[Agente extrae:<br/>número pedido, producto, motivo]
    Ambig{¿Información<br/>completa?}
    Ask[Agente pide aclaración]
    CallEstado[Llama consultar_estado_pedido]
    PedidoOK{¿Pedido<br/>existe?}
    NotFound[Responde: pedido no encontrado<br/>+ sugiere verificar número]
    CallElig[Llama verificar_elegibilidad_devolucion]
    EligOK{¿Elegible?}
    Excep{¿Excepción<br/>aplicable?<br/>defecto, vencido}
    ResponderNo[Responde con empatía:<br/>razón + alternativas<br/>+ cupón]
    HumanLoop[Sugiere validación humana<br/>con evidencia fotográfica<br/>→ devoluciones@ecomarket.com]
    CallEtiqueta[Llama generar_etiqueta_devolucion]
    Etiqueta[Recibe RMA, código,<br/>URL etiqueta, instrucciones]
    ResponderOK[Responde al cliente:<br/>etiqueta + pasos + plazo]
    End([Fin])

    Start --> Parse
    Parse --> Ambig
    Ambig -->|No| Ask --> End
    Ambig -->|Sí| CallEstado
    CallEstado --> PedidoOK
    PedidoOK -->|No| NotFound --> End
    PedidoOK -->|Sí| CallElig
    CallElig --> EligOK
    EligOK -->|No| Excep
    EligOK -->|Sí| CallEtiqueta
    Excep -->|No| ResponderNo --> End
    Excep -->|Sí| HumanLoop --> End
    CallEtiqueta --> Etiqueta --> ResponderOK --> End

    style HumanLoop fill:#fff3cd,stroke:#856404
    style ResponderNo fill:#f8d7da,stroke:#721c24
    style ResponderOK fill:#d4edda,stroke:#155724
    style NotFound fill:#f8d7da,stroke:#721c24
```

---

## 3. Flujo de consulta general (RAG)

```mermaid
flowchart LR
    User([Usuario pregunta<br/>'¿cuánto demora un envío a Cali?'])
    Agent[Agente decide:<br/>no es devolución,<br/>consulta base de conocimiento]
    Tool[consultar_base_conocimiento<br/>'tiempo de envío Cali']
    Embed[Embedding query<br/>con embeddinggemma]
    Search[ChromaDB:<br/>top-k=4 similarity search]
    Chunks[Recupera 4 chunks<br/>de politicas_envio.md y FAQ]
    LLM[LLM sintetiza<br/>respuesta con citas]
    Response[Respuesta:<br/>'Cali es Zona A → 2-4 días<br/>hábiles estándar...']

    User --> Agent --> Tool --> Embed --> Search --> Chunks --> LLM --> Response
```

---

## 4. Bucle ReAct interno del agente

```mermaid
sequenceDiagram
    participant U as Usuario
    participant A as Agente
    participant T as Tool(s)
    participant L as Logger

    U->>A: Prompt
    loop Hasta respuesta final o max_iterations
        A->>A: Thought: ¿qué necesito?
        A->>A: Action: elegir tool + args
        A->>L: log(tool_call, args)
        A->>T: invocar tool
        T->>L: log(tool_result, success/error)
        T-->>A: Observation
        A->>A: ¿Puedo responder ya?
    end
    A->>L: log(final_response, total_iterations, latencia)
    A-->>U: Respuesta formateada
```
