# Listas Restrictivas — Extractor de Terceros

Sistema de **debida diligencia (Fase A)** que automatiza la extracción de terceros relacionados (razón social, representantes legales, junta directiva, revisores fiscales, contadores, socios y beneficiarios finales) desde documentos PDF (Cámara de Comercio, RUT, Estatutos, Formularios de Vinculación) y genera el archivo Excel consolidado que el analista usará para verificar coincidencias en fuentes restrictivas (Inspector, BDME, Procuraduría, OFAC).

Está compuesto por:

- **Backend FastAPI + LangChain (LCEL)** — pipeline IA con fallback en cascada y memoria de sesión.
- **Frontend Streamlit** — interfaz para subir PDFs, lanzar la extracción y descargar el Excel.
- **Módulo legacy `src/`** — extractor basado en expresiones regulares (sin LLM), conservado como referencia/diagnóstico.
- **Docker Compose** — orquestación de los dos servicios.

---

## Arquitectura

```
┌──────────────────────┐       HTTP        ┌────────────────────────┐
│  Frontend Streamlit  │ ───────────────▶  │   Backend FastAPI      │
│  (puerto 8501)       │                   │   (puerto 8000)        │
│                      │ ◀───────────────  │                        │
└──────────────────────┘   JSON / Excel    └──────────┬─────────────┘
                                                      │
                                                      ▼
                                       ┌──────────────────────────────┐
                                       │  Pipeline LCEL (extractor)   │
                                       │  ─ Structured + Memoria      │
                                       │  ─ Structured sin memoria    │
                                       │  ─ JSON fallback             │
                                       │  ─ Modelo de respaldo        │
                                       └──────────────┬───────────────┘
                                                      │
                                ┌─────────────────────┼─────────────────────┐
                                ▼                     ▼                     ▼
                          ┌──────────┐         ┌──────────┐         ┌──────────┐
                          │  OpenAI  │         │   Kimi   │         │  Ollama  │
                          └──────────┘         └──────────┘         └──────────┘
```

---

## Estructura del proyecto

```
ListasRestrictivas/
├── backend/                  # API FastAPI + pipeline LangChain
│   ├── main.py
│   ├── extractor.py
│   ├── excel_writer.py
│   ├── models.py
│   └── config/
│       ├── agent_config.py
│       ├── examples.py
│       ├── memory_config.py
│       └── prompts.py
├── frontend/                 # UI Streamlit
│   └── app.py
├── src/                      # Extractor legacy basado en regex
│   ├── main.py
│   ├── pdf_reader.py
│   ├── entity_extractor.py
│   ├── excel_writer.py
│   └── diagnostico.py
├── data/                     # Volúmen compartido (uploads / outputs)
│   ├── uploads/
│   └── output/
├── Pdf/                      # Carpetas por contraparte (modo legacy)
├── Ejemplos/                 # Capturas de referencia del proceso manual
├── docker-compose.yml
├── Dockerfile.backend
└── Dockerfile.frontend
```

---

## Componentes (Backend)

### [backend/main.py](backend/main.py) — API FastAPI

Punto de entrada del servicio. Expone los endpoints REST y orquesta la subida de PDFs, la extracción y la generación del Excel.

| Endpoint | Método | Descripción |
|---|---|---|
| `/health` | GET | Estado del backend y proveedor LLM activo. |
| `/llm/providers` | GET | Lista los proveedores disponibles según las API keys configuradas. |
| `/llm/config` | POST | Cambia proveedor/modelo de LLM en tiempo de ejecución. |
| `/upload` | POST | Sube uno o varios PDFs a `data/uploads`. |
| `/files` | GET | Lista los PDFs en cola. |
| `/files/{filename}` | DELETE | Elimina un PDF específico. |
| `/files` | DELETE | Limpia toda la cola de PDFs. |
| `/extract` | POST | Ejecuta la extracción sobre los PDFs en cola. Acepta `filenames` y `session_id`. |
| `/download` | GET | Descarga el Excel consolidado generado. |
| `/sessions` | GET | Lista sesiones activas en memoria. |
| `/sessions/{session_id}` | DELETE | Limpia la memoria de una sesión. |

Usa `lifespan` para asegurar que `UPLOAD_DIR` y `OUTPUT_DIR` existan al arrancar, y habilita CORS abierto para que el frontend pueda consumir la API.

---

### [backend/extractor.py](backend/extractor.py) — Pipeline LCEL de extracción

Núcleo del sistema. Lee el PDF, lo trunca a `MAX_TEXT_CHARS` y aplica un pipeline en cascada:

1. **Nivel 1** — `with_structured_output` + memoria de sesión (`_try_structured_with_memory`).
2. **Nivel 2** — `with_structured_output` sin memoria (`_try_structured`).
3. **Nivel 3** — JSON forzado por prompt, mismo modelo (`_try_json_fallback`).
4. **Nivel 4** — JSON forzado con `FALLBACK_MODEL` (OpenAI).

Cada nivel respeta `MAX_RETRIES` antes de pasar al siguiente. Todos los resultados se pasan por `normalize_extraction()` para limpiar cédulas/NITs, normalizar cargos y deduplicar.

**Funciones principales:**

| Función | Propósito |
|---|---|
| `extract_text_from_pdf(path)` | Lee el PDF con PyMuPDF (`fitz`) y devuelve el texto plano. |
| `extract_terceros(path, session_id)` | Punto de entrada del pipeline; aplica la cascada de extracción. |
| `get_llm()` | Construye el LLM activo respetando el override y las API keys disponibles. |
| `set_llm_override(provider, model)` | Cambia el proveedor/modelo en runtime. |
| `get_available_providers()` | Reporta proveedores accesibles (OpenAI, Kimi, Ollama). |
| `get_llm_info()` | Retorna metadata del LLM actualmente activo. |
| `_normalize_cc / _normalize_nit / _normalize_cargo` | Reglas determinísticas de limpieza de documentos y cargos. |
| `normalize_extraction(result)` | Deduplica terceros por clave `tipo_doc:documento`. |

---

### [backend/models.py](backend/models.py) — Modelos Pydantic

Define los esquemas usados tanto por LangChain (structured output) como por la API.

| Modelo | Uso |
|---|---|
| `Tercero` | Estructura canónica de un tercero (`tipo_doc`, `documento`, `nombre`, `cargo`). |
| `DocumentExtraction` | Lista de `Tercero` devuelta por el LLM. |
| `ExtractionRequest` | Payload del endpoint `/extract` (`filenames`, `session_id`). |
| `ExtractionResponse` | Respuesta del endpoint `/extract`. |
| `TerceroRow` | Fila enriquecida con `archivo`, `nc` y `situacion` (default `NO HAY COINCIDENCIAS LA/FT/FPADM`). |
| `UploadResponse` | Respuesta del endpoint `/upload`. |
| `LLMConfigRequest` | Payload del endpoint `/llm/config`. |

---

### [backend/excel_writer.py](backend/excel_writer.py) — Generador de Excel

Construye el archivo `listas_restrictivas.xlsx` con el formato corporativo: cabecera azul oscuro, filas en azul claro, paneles congelados en `A2`, anchos de columna fijos y alineación específica por columna. Replica el formato que el analista usa hoy de forma manual.

Columnas: `TIPO DOC | DOCUMENTO | NOMBRE | CARGO | N.C | SITUACIÓN`.

---

### [backend/config/agent_config.py](backend/config/agent_config.py) — Configuración del agente

Define el **rol del agente** (`AGENT_ROLE`) y el system prompt asociado. Los roles disponibles son:

- `extractor` *(default)* — extracción estricta de terceros con reglas de formato (NIT con dígito de verificación, CC sin ceros a la izquierda, mayúsculas, exclusión de referencias comerciales y datos de contacto).
- `summarizer` — genera resumen ejecutivo de los terceros.
- `analyzer` — emite evaluación de riesgo SARLAFT/AML.

También expone `CONFIDENCE_THRESHOLD`, `MAX_RETRIES` y `FALLBACK_MODEL`, todos parametrizables vía variables de entorno.

---

### [backend/config/prompts.py](backend/config/prompts.py) — Plantillas LCEL

Construye los dos prompts usados por el pipeline:

- `build_extraction_prompt()` — `[system] + [few-shot] + [history] + [human]`. Es el prompt principal.
- `build_json_fallback_prompt()` — añade instrucción explícita de formato JSON; se usa con modelos sin function calling (típicamente Ollama).

---

### [backend/config/examples.py](backend/config/examples.py) — Few-shot examples

Cuatro ejemplos curados a partir de documentos reales (Cámara de Comercio, RUT, Formulario de Vinculación) que enseñan al modelo:

1. NIT con dígito de verificación.
2. CC sin ceros a la izquierda.
3. Cómo ignorar "quien diligencia", teléfonos y correos.
4. Cómo concatenar dígitos separados por espacios y nombres en múltiples líneas.

---

### [backend/config/memory_config.py](backend/config/memory_config.py) — Memoria de sesión

Gestiona el historial de mensajes por `session_id` (para procesar varios documentos de una misma contraparte sin duplicar terceros). Soporta tres modos:

| Modo | Comportamiento |
|---|---|
| `buffer` *(default)* | Retiene las últimas `MEMORY_WINDOW` interacciones. |
| `summary` | Consolida interacciones antiguas en un `SystemMessage` con las entidades ya vistas. |
| `none` | Sin memoria (cada documento es independiente). |

Funciones expuestas: `get_session_history`, `clear_session`, `list_sessions`.

---

## Componentes (Frontend)

### [frontend/app.py](frontend/app.py) — Interfaz Streamlit

Aplicación web con flujo en tres pasos:

1. **Cargar PDFs** — file uploader con drag & drop; los PDFs viajan a `/upload`.
2. **Extraer terceros** — botón que llama a `/extract` con barra de progreso.
3. **Vista previa y descarga** — tabla interactiva, métricas (total, NITs, CCs, archivos) y botón de descarga del Excel.

La sidebar muestra:
- Estado del backend (`/health`) y modelo LLM activo.
- Selector de proveedor/modelo (`/llm/providers`, `/llm/config`).
- Cola de archivos con botón individual de borrado.

Lee `API_URL` y `REQUEST_TIMEOUT` de variables de entorno.

---

## Componentes legacy (src/)

Implementación previa **sin LLM**, basada únicamente en expresiones regulares. Se mantiene como referencia y para diagnóstico offline.

### [src/main.py](src/main.py)
Recorre `Pdf/<contraparte>/` carpeta por carpeta, extrae terceros con regex y genera un Excel por contraparte en `output/lista - <nombre>.xlsx`.

### [src/pdf_reader.py](src/pdf_reader.py)
Lee el PDF con `pdfplumber`; si el texto extraído es menor a 200 caracteres (PDF escaneado), recurre a OCR con `pytesseract` + `pdf2image`.

### [src/entity_extractor.py](src/entity_extractor.py)
Detecta el tipo de documento (`CAMARA_COMERCIO`, `RUT`, `ESTATUTOS`, `OTRO`) y aplica un extractor específico:

- `_extract_from_camara_comercio` — divide el texto en secciones por cargo y aplica regex de pares (nombre, cédula).
- `_extract_from_rut` — usa el formato DIAN (`984. Nombre`, `985. Cargo`, `986. Número`).
- `_extract_from_estatutos` — captura fundadores por la fórmula "*de nacionalidad colombiana ... cédula de ciudadanía No. X*".

Incluye normalización (`_norm`), validación de nombres/cédulas, extracción de NIT y razón social, y `deduplicate()`.

### [src/excel_writer.py](src/excel_writer.py)
Versión equivalente a [backend/excel_writer.py](backend/excel_writer.py) pero para el `Tercero` dataclass del módulo legacy.

### [src/diagnostico.py](src/diagnostico.py)
Script utilitario que imprime el texto extraído de cada PDF en `Pdf/**/*.pdf` (primeros 4000 caracteres). Útil para depurar problemas de OCR o de parsing.

---

## Infraestructura

### [docker-compose.yml](docker-compose.yml)
Orquesta dos servicios en la red `listas-net`:

- **backend** — construye desde [Dockerfile.backend](Dockerfile.backend), monta `./data` y `./backend` (hot-reload), expone `8000`, incluye healthcheck y `host.docker.internal` para alcanzar un Ollama del host.
- **frontend** — construye desde [Dockerfile.frontend](Dockerfile.frontend), monta `./frontend` (hot-reload), expone `8501`, depende del backend.

### [Dockerfile.backend](Dockerfile.backend)
Python 3.11-slim + dependencias de `backend/requirements.txt`; arranca uvicorn con `--reload`.

### [Dockerfile.frontend](Dockerfile.frontend)
Python 3.11-slim + dependencias de `frontend/requirements.txt`; arranca Streamlit en modo headless.

---

## Cómo ejecutar

> Todo el desarrollo y la operación deben hacerse con **Docker Compose** (no se ejecuta nada directamente en el host).

```powershell
# Levantar el stack
docker compose up --build

# Frontend: http://localhost:8501
# Backend:  http://localhost:8000/docs
```

Las variables de entorno se cargan desde `.env`. Variables relevantes:

| Variable | Descripción |
|---|---|
| `OPENAI_API_KEY` | Habilita el proveedor OpenAI. |
| `OPENAI_MODEL` | Modelo OpenAI por defecto (ej. `gpt-4o-mini`). |
| `KIMI_API_KEY` | Habilita el proveedor Kimi (Moonshot). |
| `KIMI_MODEL` | Modelo Kimi por defecto. |
| `OLLAMA_BASE_URL` | URL del servidor Ollama (default `http://ollama:11434`). |
| `OLLAMA_MODEL` | Modelo Ollama por defecto. |
| `AGENT_ROLE` | `extractor` / `summarizer` / `analyzer`. |
| `MEMORY_TYPE` | `buffer` / `summary` / `none`. |
| `MEMORY_WINDOW` | Tamaño de la ventana de memoria. |
| `MAX_RETRIES` | Intentos por nivel del pipeline. |
| `MAX_TEXT_CHARS` | Truncamiento del texto del PDF antes del LLM. |
| `FALLBACK_MODEL` | Modelo de OpenAI usado como último recurso. |

---

## Flujo funcional (Fase A — Listas Restrictivas)

1. El analista recibe los documentos de una contraparte (Cámara de Comercio, RUT, Estatutos, Formulario de Vinculación, certificados).
2. Sube los PDFs en el frontend.
3. El backend extrae los terceros con IA aplicando las reglas SARLAFT/AML.
4. Se genera el Excel consolidado con el formato corporativo.
5. El analista descarga el Excel y procede a verificar cada tercero en las fuentes restrictivas (Inspector, BDME, Procuraduría, OFAC).
