"""
Pipeline LCEL de extracción de terceros.

Flujo de ejecución por documento:
  1. (Si memoria activa)  → structured output + gestión manual de historial
  2. (Fallback)           → structured output sin memoria
  3. (Fallback)           → JSON forzado en prompt, mismo modelo
  4. (Último recurso)     → JSON forzado con FALLBACK_MODEL (OpenAI)

Cada intento respeta MAX_RETRIES antes de pasar al siguiente nivel.
Todos los resultados pasan por normalize_extraction() para limpiar CC/NIT.
"""

import json
import logging
import os
import re
from typing import Any

import fitz  # PyMuPDF
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser

from config.agent_config import FALLBACK_MODEL, MAX_RETRIES
from config.memory_config import MEMORY_TYPE, get_session_history
from config.prompts import build_extraction_prompt, build_json_fallback_prompt
from models import DocumentExtraction, Tercero

logger = logging.getLogger(__name__)

MEMORY_ENABLED = MEMORY_TYPE in ("buffer", "summary")


# ── Proveedores LLM ───────────────────────────────────────────────────────────

_LLM_OVERRIDE: dict | None = None  # {"provider": str, "model": str}

_PROVIDER_MODELS: dict[str, list[str]] = {
    "openai": ["gpt-4o-mini", "gpt-4o", "gpt-3.5-turbo"],
    "kimi":   ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
    "ollama": [],  # se rellena dinámicamente desde la variable de entorno
}


def set_llm_override(provider: str | None, model: str | None = None) -> None:
    global _LLM_OVERRIDE
    _LLM_OVERRIDE = {"provider": provider, "model": model} if provider else None
    logger.info("LLM override: %s", _LLM_OVERRIDE)


def get_available_providers() -> list[dict]:
    providers = []
    if os.getenv("OPENAI_API_KEY"):
        providers.append({"provider": "openai", "models": _PROVIDER_MODELS["openai"]})
    if os.getenv("KIMI_API_KEY"):
        providers.append({"provider": "kimi", "models": _PROVIDER_MODELS["kimi"]})
    ollama_model = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
    providers.append({"provider": "ollama", "models": [ollama_model]})
    return providers


def _openai_llm(model: str) -> Any:
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, temperature=0, max_retries=2)


def _kimi_llm(model: str | None = None) -> Any:
    from langchain_openai import ChatOpenAI
    model = model or os.getenv("KIMI_MODEL", "moonshot-v1-8k")
    return ChatOpenAI(
        model=model,
        api_key=os.getenv("KIMI_API_KEY"),
        base_url="https://api.moonshot.cn/v1",
        temperature=0,
        max_retries=2,
    )


def _ollama_llm(model: str | None = None) -> Any:
    from langchain_ollama import ChatOllama
    base_url = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
    model = model or os.getenv("OLLAMA_MODEL", "llama3.2")
    return ChatOllama(base_url=base_url, model=model, temperature=0)


def _build_llm(provider: str, model: str | None) -> Any:
    if provider == "openai":
        m = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        logger.info("LLM: OpenAI / %s", m)
        return _openai_llm(m)
    if provider == "kimi":
        m = model or os.getenv("KIMI_MODEL", "moonshot-v1-8k")
        logger.info("LLM: Kimi / %s", m)
        return _kimi_llm(m)
    m = model or os.getenv("OLLAMA_MODEL", "llama3.2")
    logger.info("LLM: Ollama / %s", m)
    return _ollama_llm(m)


def get_llm() -> Any:
    if _LLM_OVERRIDE and _LLM_OVERRIDE.get("provider"):
        return _build_llm(_LLM_OVERRIDE["provider"], _LLM_OVERRIDE.get("model"))
    if os.getenv("OPENAI_API_KEY"):
        return _build_llm("openai", None)
    if os.getenv("KIMI_API_KEY"):
        return _build_llm("kimi", None)
    return _build_llm("ollama", None)


def _get_fallback_llm() -> Any:
    if os.getenv("OPENAI_API_KEY") and FALLBACK_MODEL:
        logger.info("LLM fallback: OpenAI / %s", FALLBACK_MODEL)
        return _openai_llm(FALLBACK_MODEL)
    return get_llm()


def get_llm_info() -> dict:
    if _LLM_OVERRIDE and _LLM_OVERRIDE.get("provider"):
        provider = _LLM_OVERRIDE["provider"]
        model = _LLM_OVERRIDE.get("model") or {
            "openai": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "kimi":   os.getenv("KIMI_MODEL", "moonshot-v1-8k"),
            "ollama": os.getenv("OLLAMA_MODEL", "llama3.2"),
        }.get(provider, "—")
        return {"provider": provider, "model": model, "source": "override"}
    if os.getenv("OPENAI_API_KEY"):
        return {"provider": "openai", "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini")}
    if os.getenv("KIMI_API_KEY"):
        return {"provider": "kimi", "model": os.getenv("KIMI_MODEL", "moonshot-v1-8k")}
    return {
        "provider": "ollama",
        "model": os.getenv("OLLAMA_MODEL", "llama3.2"),
        "base_url": os.getenv("OLLAMA_BASE_URL", "http://ollama:11434"),
    }


# ── Normalización de documentos ───────────────────────────────────────────────

def _normalize_cc(doc: str) -> str:
    """Elimina separadores y ceros a la izquierda de cédulas."""
    digits = re.sub(r"[^\d]", "", doc)
    return digits.lstrip("0") or digits  # nunca devolver string vacío


def _normalize_nit(doc: str) -> str:
    """Garantiza formato XXXXXXXXX-D con guión antes del dígito de verificación."""
    # Eliminar puntos y espacios antes de evaluar si ya tiene guión
    clean = re.sub(r"[.\s]", "", doc)
    if "-" in clean:
        parts = clean.split("-", 1)
        base = re.sub(r"[^\d]", "", parts[0])
        digit = re.sub(r"[^\d]", "", parts[1])
        return f"{base}-{digit}" if digit else base
    digits = re.sub(r"[^\d]", "", clean)
    # Si hay 10+ dígitos, el último es el dígito de verificación
    if len(digits) >= 10:
        return f"{digits[:-1]}-{digits[-1]}"
    return digits


_CARGO_MAP: list[tuple[str, str]] = [
    ("REPRE LEGAL SUP", "REPRESENTANTE LEGAL SUPLENTE"),
    ("REPRESENTANTE LEGAL SUPLENTE", "REPRESENTANTE LEGAL SUPLENTE"),
    ("REPRE LEGAL", "REPRESENTANTE LEGAL"),
    ("REPRESENTANTE LEGAL", "REPRESENTANTE LEGAL"),
    ("GERENTE GENERAL", "REPRESENTANTE LEGAL"),
    ("GERENTE", "REPRESENTANTE LEGAL"),
    ("REVISOR FISCAL PRINCIPAL", "REVISOR FISCAL PRINCIPAL"),
    ("REVISOR FISCAL SUPLENTE", "REVISOR FISCAL SUPLENTE"),
    ("REVISOR FISCAL", "REVISOR FISCAL PRINCIPAL"),
    ("JUNTA DIRECTIVA SUPLENTE", "JUNTA DIRECTIVA SUPLENTE"),
    ("JUNTA DIRECTIVA", "JUNTA DIRECTIVA"),
    ("BENEFICIARIO FINAL", "BENEFICIARIO FINAL"),
    ("ACCIONISTA", "SOCIO"),
    ("SOCIO", "SOCIO"),
    ("CONTADOR", "CONTADOR"),
    ("RAZÓN SOCIAL", "RAZÓN SOCIAL"),
    ("RAZON SOCIAL", "RAZÓN SOCIAL"),
]


def _normalize_cargo(cargo: str) -> str:
    key = cargo.upper().strip()
    for pattern, normalized in _CARGO_MAP:
        if pattern in key:
            return normalized
    return key


def _normalize_tercero(t: Tercero) -> Tercero:
    tipo = t.tipo_doc.upper().strip()
    if tipo == "CC":
        doc = _normalize_cc(t.documento)
    elif tipo == "NIT":
        doc = _normalize_nit(t.documento)
    else:
        doc = re.sub(r"[^\d\-]", "", t.documento)

    return Tercero(
        tipo_doc=tipo,
        documento=doc,
        nombre=t.nombre.upper().strip(),
        cargo=_normalize_cargo(t.cargo),
    )


def normalize_extraction(result: DocumentExtraction) -> DocumentExtraction:
    seen: set[str] = set()
    unique: list[Tercero] = []
    for t in result.terceros:
        normalized = _normalize_tercero(t)
        key = f"{normalized.tipo_doc}:{normalized.documento}"
        if key not in seen:
            seen.add(key)
            unique.append(normalized)
    return DocumentExtraction(terceros=unique)


# ── Lectura de PDF ────────────────────────────────────────────────────────────

def extract_text_from_pdf(pdf_path: str) -> str:
    doc = fitz.open(pdf_path)
    pages = [page.get_text() for page in doc]
    doc.close()
    return "\n".join(pages)


# ── Parseo de JSON libre ──────────────────────────────────────────────────────

def _parse_json_output(raw: str) -> DocumentExtraction:
    start = raw.find("{")
    end = raw.rfind("}") + 1
    if start < 0 or end <= start:
        raise ValueError("No se encontró JSON válido en la respuesta del modelo")
    data = json.loads(raw[start:end])
    return DocumentExtraction(**data)


# ── Chains LCEL ───────────────────────────────────────────────────────────────

def _try_structured(text: str, llm: Any) -> DocumentExtraction:
    """Cadena primaria: structured output sin memoria (más confiable)."""
    prompt = build_extraction_prompt()
    chain = prompt.partial(history=[]) | llm.with_structured_output(DocumentExtraction)
    return chain.invoke({"text": text})


def _try_structured_with_memory(text: str, llm: Any, session_id: str) -> DocumentExtraction:
    """
    Cadena con memoria: structured output + gestión manual del historial.
    Combina la fiabilidad de with_structured_output con el contexto acumulado.
    """
    history = get_session_history(session_id)

    prompt = build_extraction_prompt()
    chain = prompt | llm.with_structured_output(DocumentExtraction)

    result = chain.invoke({"text": text, "history": history.messages})

    # Guardar el intercambio en memoria (resumen del texto + JSON de terceros)
    text_snippet = text[:300] + ("…" if len(text) > 300 else "")
    history.add_messages([
        HumanMessage(content=text_snippet),
        AIMessage(content=json.dumps(
            {"terceros": [t.model_dump() for t in result.terceros]},
            ensure_ascii=False,
        )),
    ])

    return result


def _try_json_fallback(text: str, llm: Any) -> DocumentExtraction:
    """Cadena de respaldo: JSON forzado en prompt, sin memoria."""
    prompt = build_json_fallback_prompt()
    chain = prompt.partial(history=[]) | llm | StrOutputParser()
    raw = chain.invoke({"text": text})
    return _parse_json_output(raw)


# ── Pipeline principal ────────────────────────────────────────────────────────

def extract_terceros(pdf_path: str, session_id: str = "default") -> DocumentExtraction:
    """
    Extrae terceros de un PDF aplicando el pipeline LCEL en cascada.

    Args:
        pdf_path:   Ruta absoluta al archivo PDF.
        session_id: ID de sesión para compartir memoria entre documentos del mismo caso.

    Returns:
        DocumentExtraction con terceros normalizados y deduplicados.
    """
    text = extract_text_from_pdf(pdf_path)

    if not text.strip():
        logger.warning("Sin texto extraído en %s — puede ser PDF escaneado", pdf_path)
        return DocumentExtraction(terceros=[])

    max_chars = int(os.getenv("MAX_TEXT_CHARS", "8000"))
    if len(text) > max_chars:
        logger.info("Texto de %s truncado a %d caracteres", pdf_path, max_chars)
        text = text[:max_chars]

    llm = get_llm()
    last_error: Exception | None = None

    # ── Nivel 1: structured output con memoria ────────────────────────────────
    if MEMORY_ENABLED:
        for attempt in range(MAX_RETRIES):
            try:
                result = _try_structured_with_memory(text, llm, session_id)
                result = normalize_extraction(result)
                logger.info(
                    "Memoria+structured OK — %d terceros en %s (intento %d)",
                    len(result.terceros), pdf_path, attempt + 1,
                )
                return result
            except Exception as e:
                last_error = e
                logger.warning(
                    "Memoria+structured intento %d/%d falló en %s: %s",
                    attempt + 1, MAX_RETRIES, pdf_path, e,
                )

    # ── Nivel 2: structured output sin memoria ────────────────────────────────
    for attempt in range(MAX_RETRIES):
        try:
            result = _try_structured(text, llm)
            result = normalize_extraction(result)
            logger.info(
                "Structured output OK — %d terceros en %s (intento %d)",
                len(result.terceros), pdf_path, attempt + 1,
            )
            return result
        except Exception as e:
            last_error = e
            logger.warning(
                "Structured output intento %d/%d falló en %s: %s",
                attempt + 1, MAX_RETRIES, pdf_path, e,
            )

    # ── Nivel 3: JSON fallback, mismo modelo ─────────────────────────────────
    for attempt in range(MAX_RETRIES):
        try:
            result = _try_json_fallback(text, llm)
            result = normalize_extraction(result)
            logger.info(
                "JSON fallback OK — %d terceros en %s (intento %d)",
                len(result.terceros), pdf_path, attempt + 1,
            )
            return result
        except Exception as e:
            last_error = e
            logger.warning(
                "JSON fallback intento %d/%d falló en %s: %s",
                attempt + 1, MAX_RETRIES, pdf_path, e,
            )

    # ── Nivel 4: modelo de respaldo (FALLBACK_MODEL) ─────────────────────────
    if os.getenv("OPENAI_API_KEY") and FALLBACK_MODEL:
        fallback_llm = _get_fallback_llm()
        try:
            result = _try_json_fallback(text, fallback_llm)
            result = normalize_extraction(result)
            logger.info(
                "Fallback model (%s) OK — %d terceros en %s",
                FALLBACK_MODEL, len(result.terceros), pdf_path,
            )
            return result
        except Exception as e:
            last_error = e
            logger.error("Fallback model falló en %s: %s", pdf_path, e)

    raise RuntimeError(
        f"Todos los intentos de extracción fallaron para {pdf_path}"
    ) from last_error
