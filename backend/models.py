from typing import List, Optional

from pydantic import BaseModel, Field


# ── Modelos de extracción (LangChain Structured Output) ──────────────────────

class Tercero(BaseModel):
    tipo_doc: str = Field(
        description="Tipo de documento: NIT para personas jurídicas, CC para personas naturales"
    )
    documento: str = Field(
        description=(
            "Número sin puntos ni espacios. "
            "CC: sin ceros a la izquierda. "
            "NIT: con dígito de verificación y guión (ej: 900243606-0)"
        )
    )
    nombre: str = Field(
        description="Nombre completo o razón social en MAYÚSCULAS"
    )
    cargo: str = Field(
        description=(
            "Cargo o rol: RAZÓN SOCIAL, REPRESENTANTE LEGAL, REPRESENTANTE LEGAL SUPLENTE, "
            "JUNTA DIRECTIVA, JUNTA DIRECTIVA SUPLENTE, REVISOR FISCAL PRINCIPAL, "
            "REVISOR FISCAL SUPLENTE, CONTADOR, SOCIO, BENEFICIARIO FINAL"
        )
    )


class DocumentExtraction(BaseModel):
    terceros: List[Tercero] = Field(
        default_factory=list,
        description="Lista completa de todos los terceros encontrados en el documento"
    )


# ── Modelos de API ────────────────────────────────────────────────────────────

class ExtractionRequest(BaseModel):
    filenames: Optional[List[str]] = Field(
        default=None,
        description="Lista de archivos a procesar. Si es null, procesa todos los PDFs en cola."
    )
    session_id: str = Field(
        default="default",
        description="ID de sesión para compartir memoria entre documentos del mismo caso."
    )


class TerceroRow(BaseModel):
    archivo: str = ""
    tipo_doc: str
    documento: str
    nombre: str
    cargo: str
    nc: str = ""
    situacion: str = "NO HAY COINCIDENCIAS LA/FT/FPADM"


class UploadResponse(BaseModel):
    uploaded: List[str]
    total: int


class ExtractionResponse(BaseModel):
    terceros: List[TerceroRow]
    total: int
    errors: List[dict]
    excel_available: bool
    session_id: str = "default"


class LLMConfigRequest(BaseModel):
    provider: str
    model: Optional[str] = None
