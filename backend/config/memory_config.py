"""
Configuración de memoria para el agente de extracción.

MEMORY_TYPE=buffer  → Mantiene las últimas N interacciones completas (mensajes)
MEMORY_TYPE=summary → Consolida interacciones antiguas en un resumen de entidades ya vistas
MEMORY_TYPE=none    → Sin memoria (independiente por documento)

MEMORY_WINDOW=5 → Número de pares (humano + IA) a retener en modo buffer
"""

import json
import os
from typing import Dict

from langchain_core.chat_history import BaseChatMessageHistory, InMemoryChatMessageHistory
from langchain_core.messages import AIMessage, SystemMessage

MEMORY_TYPE: str = os.getenv("MEMORY_TYPE", "buffer")
MEMORY_WINDOW: int = int(os.getenv("MEMORY_WINDOW", "5"))

_store: Dict[str, InMemoryChatMessageHistory] = {}


def _extract_entities(messages: list) -> set[str]:
    """Extrae nombres y documentos de mensajes AI que contienen JSON de terceros."""
    entities: set[str] = set()
    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue
        try:
            data = json.loads(msg.content)
            for t in data.get("terceros", []):
                nombre = t.get("nombre", "").strip()
                doc = t.get("documento", "").strip()
                if nombre and doc:
                    entities.add(f"{nombre} ({doc})")
        except (json.JSONDecodeError, AttributeError, TypeError):
            pass
    return entities


def get_session_history(session_id: str) -> BaseChatMessageHistory:
    """
    Retorna el historial de la sesión aplicando la política de memoria configurada.
    Modifica el historial in-place según MEMORY_TYPE y MEMORY_WINDOW.
    """
    if session_id not in _store:
        _store[session_id] = InMemoryChatMessageHistory()

    history = _store[session_id]
    max_messages = MEMORY_WINDOW * 2  # 1 par = HumanMessage + AIMessage

    if MEMORY_TYPE == "buffer":
        # Retiene los últimos N pares de mensajes
        if len(history.messages) > max_messages:
            history.messages = history.messages[-max_messages:]

    elif MEMORY_TYPE == "summary":
        # Consolida mensajes antiguos en un resumen de entidades ya procesadas
        if len(history.messages) > max_messages:
            older = history.messages[:-max_messages]
            recent = history.messages[-max_messages:]
            entities = _extract_entities(older)
            new_messages = list(recent)
            if entities:
                summary = SystemMessage(
                    content=(
                        "[CONTEXTO DE SESIÓN] Entidades ya extraídas en documentos anteriores "
                        "de esta misma empresa — evita duplicarlas:\n"
                        + "\n".join(f"  • {e}" for e in sorted(entities))
                    )
                )
                new_messages = [summary] + new_messages
            history.messages = new_messages

    return history


def clear_session(session_id: str) -> None:
    """Limpia el historial de una sesión específica."""
    if session_id in _store:
        _store[session_id].clear()


def list_sessions() -> list[str]:
    """Lista los IDs de sesión activos en memoria."""
    return list(_store.keys())
