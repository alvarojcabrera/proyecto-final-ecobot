"""Interfaz Streamlit del agente EcoBot.

Ejecutar:
    streamlit run app.py
"""

from __future__ import annotations

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage

from src.agent import run_agent
from src.config import LLM_MODEL, EMBEDDING_MODEL
from src.logger import new_session_id


# ─── Configuración de la página ───────────────────────────────────────────────
st.set_page_config(
    page_title="EcoBot — Asistente EcoMarket",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Estado de la sesión ──────────────────────────────────────────────────────
if "session_id" not in st.session_state:
    st.session_state.session_id = new_session_id()
if "messages" not in st.session_state:
    st.session_state.messages = []  # lista de dicts {role, content, steps, elapsed}
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []  # mensajes en formato LangChain


# ─── Sidebar: información y controles ────────────────────────────────────────
with st.sidebar:
    st.title("🌿 EcoBot")
    st.caption("Asistente virtual de EcoMarket")
    st.divider()

    st.subheader("Stack")
    st.markdown(
        f"""
        - **LLM**: `{LLM_MODEL}`
        - **Embeddings**: `{EMBEDDING_MODEL}`
        - **Vector DB**: ChromaDB
        - **Marco**: LangChain
        - **Modo**: 100% local (Ollama)
        """
    )

    st.divider()
    st.subheader("Sesión")
    st.code(st.session_state.session_id, language=None)

    if st.button("🔄 Nueva conversación", use_container_width=True):
        st.session_state.session_id = new_session_id()
        st.session_state.messages = []
        st.session_state.chat_history = []
        st.rerun()

    st.divider()
    st.subheader("Prompts de prueba")
    sample_prompts = [
        "¿Dónde está mi pedido ECO-10002?",
        "Quiero devolver la botella del pedido ECO-10001, no me gustó el color.",
        "Pedido ECO-10003, shampoo sólido, me causó alergia.",
        "Compré un protector solar (pedido ECO-10009) y el sello llegó roto.",
        "¿Cuánto demora un envío a Cali?",
        "¿Cuáles son los tipos de bolsas que venden?",
        "Hola, ¿qué puedes hacer?",
    ]
    for p in sample_prompts:
        if st.button(p, use_container_width=True, key=f"sample_{hash(p)}"):
            st.session_state.pending_prompt = p
            st.rerun()


# ─── Área principal ───────────────────────────────────────────────────────────
st.title("🌿 EcoBot — Atención al cliente EcoMarket")
st.caption(
    "Agente conversacional con herramientas de pedidos, devoluciones y consulta RAG. "
    "Hecho con LangChain + Ollama + ChromaDB + Streamlit."
)

# Render del historial
for msg in st.session_state.messages:
    with st.chat_message(msg["role"], avatar="🌿" if msg["role"] == "assistant" else "🧑"):
        st.markdown(msg["content"])
        if msg.get("steps"):
            with st.expander(
                f"🔧 Trazas del agente ({len(msg['steps'])} tool calls · {msg.get('elapsed', 0):.0f} ms)"
            ):
                for i, (action, observation) in enumerate(msg["steps"], start=1):
                    st.markdown(f"**Paso {i}: `{action.tool}`**")
                    st.json(action.tool_input)
                    obs_preview = str(observation)
                    if len(obs_preview) > 800:
                        obs_preview = obs_preview[:800] + "…[truncado]"
                    st.code(obs_preview, language="json")


# Toma de input — puede venir del chat box o de un sample prompt
prompt = None
if "pending_prompt" in st.session_state:
    prompt = st.session_state.pending_prompt
    del st.session_state.pending_prompt

user_input = st.chat_input("Escribe tu pregunta o solicitud…")
if user_input:
    prompt = user_input

if prompt:
    # Mostrar el mensaje del usuario inmediatamente
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user", avatar="🧑"):
        st.markdown(prompt)

    # Ejecutar el agente
    with st.chat_message("assistant", avatar="🌿"):
        with st.spinner("EcoBot está pensando…"):
            result = run_agent(
                prompt,
                chat_history=st.session_state.chat_history,
                session_id=st.session_state.session_id,
            )
        output = result["output"]
        steps = result["intermediate_steps"]
        elapsed = result["elapsed_ms"]

        st.markdown(output)

        if result["error"]:
            st.error(f"⚠️ Error técnico: {result['error']}")

        if steps:
            with st.expander(
                f"🔧 Trazas del agente ({len(steps)} tool calls · {elapsed:.0f} ms)"
            ):
                for i, (action, observation) in enumerate(steps, start=1):
                    st.markdown(f"**Paso {i}: `{action.tool}`**")
                    st.json(action.tool_input)
                    obs_preview = str(observation)
                    if len(obs_preview) > 800:
                        obs_preview = obs_preview[:800] + "…[truncado]"
                    st.code(obs_preview, language="json")

    # Persistir en el historial
    st.session_state.messages.append({
        "role": "assistant",
        "content": output,
        "steps": steps,
        "elapsed": elapsed,
    })
    st.session_state.chat_history.append(HumanMessage(content=prompt))
    st.session_state.chat_history.append(AIMessage(content=output))
