"""
Streamlit — Interfaz de usuario para el Extractor de Listas Restrictivas.
"""

import os
import time

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://backend:8000")
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "600"))  # segundos

# ── Configuración de página ───────────────────────────────────────────────────

st.set_page_config(
    page_title="Extractor de Listas Restrictivas",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stButton > button { border-radius: 8px; }
    .stDownloadButton > button { border-radius: 8px; }
    div[data-testid="stFileUploader"] { border: 2px dashed #2E6DA4; border-radius: 10px; padding: 1rem; }
    .status-ok  { color: #28a745; font-weight: bold; }
    .status-err { color: #dc3545; font-weight: bold; }
    </style>
    """,
    unsafe_allow_html=True,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _api(method: str, path: str, **kwargs) -> requests.Response | None:
    try:
        return requests.request(method, f"{API_URL}{path}", **kwargs)
    except requests.ConnectionError:
        st.error("❌ No se puede conectar al backend. ¿Está corriendo el servicio?")
        return None


def _get_files() -> list[str]:
    r = _api("GET", "/files", timeout=5)
    return r.json().get("files", []) if r and r.ok else []


def _get_health() -> dict | None:
    r = _api("GET", "/health", timeout=5)
    return r.json() if r and r.ok else None


def _get_providers() -> list[dict]:
    r = _api("GET", "/llm/providers", timeout=5)
    return r.json().get("providers", []) if r and r.ok else []


def _set_llm(provider: str, model: str | None) -> dict | None:
    payload = {"provider": provider, "model": model}
    r = _api("POST", "/llm/config", json=payload, timeout=5)
    return r.json() if r and r.ok else None


# ── Sidebar ───────────────────────────────────────────────────────────────────

with st.sidebar:
    st.image("https://img.icons8.com/color/96/document--v1.png", width=60)
    st.title("Listas Restrictivas")
    st.caption("Extracción automática de terceros con IA")
    st.divider()

    # Estado del backend
    st.subheader("⚙️ Estado del sistema")
    health = _get_health()
    if health:
        st.markdown('<span class="status-ok">● Backend activo</span>', unsafe_allow_html=True)
        llm = health.get("llm", {})
        st.info(
            f"**Proveedor:** {llm.get('provider', '—')}\n\n"
            f"**Modelo:** `{llm.get('model', '—')}`"
        )
    else:
        st.markdown('<span class="status-err">● Backend no disponible</span>', unsafe_allow_html=True)

    st.divider()

    # Selector de modelo IA
    st.subheader("🤖 Modelo de IA")
    providers_data = _get_providers()
    if providers_data:
        provider_names = [p["provider"] for p in providers_data]
        current_provider = health.get("llm", {}).get("provider", provider_names[0]) if health else provider_names[0]
        sel_provider = st.selectbox(
            "Proveedor",
            options=provider_names,
            index=provider_names.index(current_provider) if current_provider in provider_names else 0,
            key="sel_provider",
        )
        models_for_provider = next(
            (p["models"] for p in providers_data if p["provider"] == sel_provider), []
        )
        current_model = health.get("llm", {}).get("model", "") if health else ""
        sel_model = st.selectbox(
            "Modelo",
            options=models_for_provider,
            index=models_for_provider.index(current_model) if current_model in models_for_provider else 0,
            key="sel_model",
        ) if models_for_provider else st.text_input("Modelo", value=current_model, key="sel_model_text")

        if st.button("Aplicar", use_container_width=True):
            result = _set_llm(sel_provider, sel_model or None)
            if result:
                cfg = result.get("configured", {})
                st.success(f"✅ {cfg.get('provider')} / `{cfg.get('model')}`")
                time.sleep(0.4)
                st.rerun()
            else:
                st.error("No se pudo aplicar la configuración.")
    else:
        st.caption("Backend no disponible.")

    st.divider()

    # Archivos cargados
    st.subheader("📁 Archivos en cola")
    files = _get_files()
    if files:
        for fname in files:
            col1, col2 = st.columns([4, 1])
            col1.markdown(f"📄 `{fname}`")
            if col2.button("🗑", key=f"del_{fname}", help=f"Eliminar {fname}"):
                r = _api("DELETE", f"/files/{fname}", timeout=5)
                if r and r.ok:
                    st.success(f"Eliminado: {fname}")
                    time.sleep(0.5)
                    st.rerun()

        st.caption(f"{len(files)} archivo(s) en cola")
        if st.button("🗑️ Limpiar todo", use_container_width=True):
            _api("DELETE", "/files", timeout=5)
            st.rerun()
    else:
        st.caption("Sin archivos. Sube PDFs en el área principal.")


# ── Área principal ────────────────────────────────────────────────────────────

st.title("🔍 Extractor de Listas Restrictivas")
st.markdown(
    "Carga documentos PDF (Cámara de Comercio, RUT, Estatutos, Formularios), "
    "la IA extrae automáticamente los terceros y genera el Excel consolidado."
)
st.divider()

# ── Paso 1: Carga de archivos ─────────────────────────────────────────────────

# El contador en session_state resetea el widget tras cada upload exitoso,
# evitando que Streamlit reintente subir los mismos archivos en el re-run.
if "upload_key" not in st.session_state:
    st.session_state["upload_key"] = 0

st.subheader("① Cargar documentos PDF")
uploaded_files = st.file_uploader(
    "Arrastra y suelta aquí o haz clic para seleccionar",
    type=["pdf"],
    accept_multiple_files=True,
    label_visibility="collapsed",
    key=f"file_uploader_{st.session_state['upload_key']}",
)

if uploaded_files:
    with st.spinner(f"Subiendo {len(uploaded_files)} archivo(s)…"):
        payload = [
            ("files", (f.name, f.getvalue(), "application/pdf"))
            for f in uploaded_files
        ]
        r = _api("POST", "/upload", files=payload, timeout=30)
        if r and r.ok:
            data = r.json()
            st.session_state["upload_key"] += 1  # resetea el widget
            st.success(f"✅ {data['total']} archivo(s) cargados correctamente.")
            time.sleep(0.5)
            st.rerun()
        elif r:
            st.error(f"Error al subir: {r.text}")

st.divider()

# ── Paso 2: Extracción ────────────────────────────────────────────────────────

st.subheader("② Extraer terceros con IA")

files = _get_files()
if not files:
    st.info("Primero carga al menos un PDF en el paso anterior.")
else:
    st.markdown(f"Se procesarán **{len(files)}** archivo(s): {', '.join(f'`{f}`' for f in files)}")

    if st.button("🚀 Iniciar extracción", type="primary", use_container_width=True, disabled=not files):
        progress = st.progress(0, text="Iniciando…")
        status_area = st.empty()

        with st.spinner("Analizando documentos con IA… (puede tomar varios minutos)"):
            progress.progress(10, text="Enviando documentos al modelo…")
            r = _api("POST", "/extract", timeout=REQUEST_TIMEOUT)

        progress.progress(100, text="Completado")

        if r and r.ok:
            result = r.json()
            st.session_state["last_result"] = result
            total = result["total"]
            errors = result["errors"]

            if total > 0:
                status_area.success(f"✅ Se extrajeron **{total}** tercero(s).")
            else:
                status_area.warning("No se encontraron terceros. Revisa los documentos o el modelo.")

            for err in errors:
                st.warning(f"⚠️ `{err['archivo']}`: {err['error']}")
        elif r:
            st.error(f"Error en la extracción: {r.json().get('detail', r.text)}")

st.divider()

# ── Paso 3: Resultados y descarga ────────────────────────────────────────────

st.subheader("③ Vista previa y descarga")

result = st.session_state.get("last_result")

if not result or not result.get("terceros"):
    st.info("Los resultados aparecerán aquí tras ejecutar la extracción.")
else:
    terceros = result["terceros"]
    df = pd.DataFrame(terceros)

    # Renombrar columnas para mostrar
    col_map = {
        "tipo_doc": "TIPO DOC",
        "documento": "DOCUMENTO",
        "nombre": "NOMBRE",
        "cargo": "CARGO",
        "nc": "N.C",
        "situacion": "SITUACIÓN",
        "archivo": "ARCHIVO",
    }
    df = df.rename(columns=col_map)

    # Métricas rápidas
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total terceros", len(df))
    m2.metric("NITs", len(df[df["TIPO DOC"] == "NIT"]))
    m3.metric("Cédulas (CC)", len(df[df["TIPO DOC"] == "CC"]))
    m4.metric("Archivos", df["ARCHIVO"].nunique() if "ARCHIVO" in df.columns else "—")

    # Tabla interactiva
    display_cols = [c for c in ["TIPO DOC", "DOCUMENTO", "NOMBRE", "CARGO", "N.C", "SITUACIÓN"] if c in df.columns]
    st.dataframe(
        df[display_cols],
        use_container_width=True,
        height=420,
        column_config={
            "TIPO DOC":  st.column_config.TextColumn(width="small"),
            "DOCUMENTO": st.column_config.TextColumn(width="medium"),
            "NOMBRE":    st.column_config.TextColumn(width="large"),
            "CARGO":     st.column_config.TextColumn(width="large"),
            "N.C":       st.column_config.TextColumn(width="small"),
            "SITUACIÓN": st.column_config.TextColumn(width="large"),
        },
    )

    # Botón de descarga
    r_dl = _api("GET", "/download", timeout=15)
    if r_dl and r_dl.ok:
        st.download_button(
            label="📥 Descargar Excel consolidado",
            data=r_dl.content,
            file_name="listas_restrictivas.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
        )
    else:
        st.warning("No se pudo preparar el archivo de descarga.")
