"""
FastAPI — Extractor de Terceros para Listas Restrictivas
Endpoints: upload, list, delete, extract, download, session, health
"""

import logging
import os
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from excel_writer import write_excel
from extractor import extract_terceros, get_available_providers, get_llm_info, set_llm_override
from config.memory_config import clear_session, list_sessions
from models import ExtractionRequest, ExtractionResponse, LLMConfigRequest, TerceroRow, UploadResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "/data/uploads"))
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "/data/output"))
EXCEL_PATH = OUTPUT_DIR / "listas_restrictivas.xlsx"


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("Directorios listos: %s | %s", UPLOAD_DIR, OUTPUT_DIR)
    yield


app = FastAPI(
    title="Extractor de Terceros — Listas Restrictivas",
    description="Extracción automática de terceros desde documentos PDF usando IA",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health", tags=["sistema"])
def health():
    return {"status": "ok", "llm": get_llm_info()}


# ── Configuración de LLM ──────────────────────────────────────────────────────

@app.get("/llm/providers", tags=["sistema"])
def llm_providers():
    """Retorna los proveedores de LLM disponibles según las API keys configuradas."""
    return {"providers": get_available_providers(), "current": get_llm_info()}


@app.post("/llm/config", tags=["sistema"])
def llm_config(req: LLMConfigRequest):
    """Cambia el proveedor y/o modelo de LLM en tiempo de ejecución."""
    available = [p["provider"] for p in get_available_providers()]
    if req.provider not in available:
        raise HTTPException(400, f"Proveedor '{req.provider}' no disponible. Disponibles: {available}")
    set_llm_override(req.provider, req.model)
    return {"configured": get_llm_info()}


# ── Gestión de archivos ───────────────────────────────────────────────────────

@app.post("/upload", response_model=UploadResponse, tags=["archivos"])
async def upload_pdfs(files: List[UploadFile] = File(...)):
    """Sube uno o más PDFs al directorio de trabajo."""
    saved: List[str] = []
    for file in files:
        if not file.filename.lower().endswith(".pdf"):
            logger.warning("Ignorado (no PDF): %s", file.filename)
            continue
        dest = UPLOAD_DIR / file.filename
        with open(dest, "wb") as f:
            shutil.copyfileobj(file.file, f)
        logger.info("Guardado: %s", dest)
        saved.append(file.filename)
    return UploadResponse(uploaded=saved, total=len(saved))


@app.get("/files", tags=["archivos"])
def list_files():
    """Lista los PDFs disponibles para procesar."""
    pdfs = sorted(p.name for p in UPLOAD_DIR.iterdir() if p.suffix.lower() == ".pdf")
    return {"files": pdfs, "count": len(pdfs)}


@app.delete("/files/{filename}", tags=["archivos"])
def delete_file(filename: str):
    """Elimina un PDF del directorio de trabajo."""
    path = UPLOAD_DIR / filename
    if not path.exists():
        raise HTTPException(404, f"Archivo '{filename}' no encontrado")
    path.unlink()
    return {"deleted": filename}


@app.delete("/files", tags=["archivos"])
def clear_files():
    """Elimina todos los PDFs del directorio de trabajo."""
    deleted = sum(
        1 for p in UPLOAD_DIR.iterdir()
        if p.suffix.lower() == ".pdf" and p.unlink() is None
    )
    return {"deleted": deleted}


# ── Extracción ────────────────────────────────────────────────────────────────

@app.post("/extract", response_model=ExtractionResponse, tags=["extracción"])
def extract_all(request: Optional[ExtractionRequest] = Body(default=None)):
    """
    Procesa los PDFs y extrae todos los terceros usando IA.

    - `filenames`: lista de archivos a procesar (null = todos los PDFs en cola).
    - `session_id`: ID de sesión para memoria compartida entre documentos del mismo caso.
    """
    req = request or ExtractionRequest()

    if req.filenames:
        paths = [UPLOAD_DIR / f for f in req.filenames if (UPLOAD_DIR / f).exists()]
    else:
        paths = sorted(p for p in UPLOAD_DIR.iterdir() if p.suffix.lower() == ".pdf")

    if not paths:
        raise HTTPException(400, "No hay archivos PDF para procesar")

    all_rows: List[TerceroRow] = []
    errors: List[dict] = []

    for pdf_path in paths:
        logger.info("Procesando: %s (sesión: %s)", pdf_path.name, req.session_id)
        try:
            result = extract_terceros(str(pdf_path), session_id=req.session_id)
            for t in result.terceros:
                all_rows.append(
                    TerceroRow(
                        archivo=pdf_path.name,
                        tipo_doc=t.tipo_doc,
                        documento=t.documento,
                        nombre=t.nombre,
                        cargo=t.cargo,
                    )
                )
        except Exception as e:
            logger.error("Error en %s: %s", pdf_path.name, e)
            errors.append({"archivo": pdf_path.name, "error": str(e)})

    excel_available = False
    if all_rows:
        write_excel(all_rows, EXCEL_PATH)
        excel_available = True
        logger.info("Excel generado: %s (%d filas)", EXCEL_PATH, len(all_rows))

    return ExtractionResponse(
        terceros=all_rows,
        total=len(all_rows),
        errors=errors,
        excel_available=excel_available,
        session_id=req.session_id,
    )


# ── Descarga ──────────────────────────────────────────────────────────────────

@app.get("/download", tags=["extracción"])
def download_excel():
    """Descarga el Excel consolidado generado en la última extracción."""
    if not EXCEL_PATH.exists():
        raise HTTPException(404, "No hay datos extraídos. Ejecute POST /extract primero.")
    return FileResponse(
        str(EXCEL_PATH),
        filename="listas_restrictivas.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ── Gestión de sesiones / memoria ─────────────────────────────────────────────

@app.get("/sessions", tags=["memoria"])
def get_sessions():
    """Lista las sesiones activas en memoria."""
    return {"sessions": list_sessions()}


@app.delete("/sessions/{session_id}", tags=["memoria"])
def clear_memory_session(session_id: str):
    """Limpia la memoria de una sesión específica."""
    clear_session(session_id)
    return {"cleared": session_id}
