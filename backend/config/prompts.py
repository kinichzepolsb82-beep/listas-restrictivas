"""
Plantillas de prompts LCEL para el agente de extracción.

build_extraction_prompt()    → prompt principal con few-shot + placeholder de memoria
build_json_fallback_prompt() → igual pero añade instrucción de formato JSON explícito
                               (para modelos sin function calling como Ollama)
"""

from langchain_core.prompts import (
    ChatPromptTemplate,
    FewShotChatMessagePromptTemplate,
    MessagesPlaceholder,
)

from config.agent_config import get_system_prompt
from config.examples import EXTRACTION_EXAMPLES

# Formato de cada ejemplo: turno humano → turno IA
_EXAMPLE_PROMPT = ChatPromptTemplate.from_messages([
    ("human", "{input}"),
    ("ai", "{output}"),
])

# Bloque de few-shot construido con los 4 ejemplos de referencia
_FEW_SHOT = FewShotChatMessagePromptTemplate(
    examples=EXTRACTION_EXAMPLES,
    example_prompt=_EXAMPLE_PROMPT,
)

_JSON_ENFORCEMENT = (
    "\n\nIMPORTANTE: Responde ÚNICAMENTE con el JSON, sin texto adicional antes ni después. "
    'Estructura obligatoria: {{"terceros": [{{"tipo_doc": "CC|NIT", "documento": "...", '
    '"nombre": "...", "cargo": "..."}}]}}'
)

_HUMAN_TEMPLATE = "Analiza el siguiente documento y extrae todos los terceros:\n\n{text}"


def build_extraction_prompt() -> ChatPromptTemplate:
    """
    Prompt principal (LCEL).
    Estructura: [system] + [few-shot] + [history opcional] + [human]
    """
    return ChatPromptTemplate.from_messages([
        ("system", get_system_prompt()),
        _FEW_SHOT,
        MessagesPlaceholder(variable_name="history", optional=True),
        ("human", _HUMAN_TEMPLATE),
    ])


def build_json_fallback_prompt() -> ChatPromptTemplate:
    """
    Prompt alternativo que fuerza salida JSON en el system prompt.
    Usado cuando el modelo no soporta structured output (function calling).
    """
    return ChatPromptTemplate.from_messages([
        ("system", get_system_prompt() + _JSON_ENFORCEMENT),
        _FEW_SHOT,
        MessagesPlaceholder(variable_name="history", optional=True),
        ("human", _HUMAN_TEMPLATE),
    ])
