import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

SITUACION_DEFAULT = "NO HAY COINCIDENCIAS LA/FT/FPADM"

CARGO_ORDER = [
    "RAZÓN SOCIAL", "REPRESENTANTE LEGAL", "REPRESENTANTE LEGAL SUPLENTE",
    "GERENTE", "SUBGERENTE", "JUNTA DIRECTIVA", "SOCIO", "BENEFICIARIO FINAL",
    "REVISOR FISCAL PRINCIPAL", "REVISOR FISCAL SUPLENTE", "CONTADOR",
]


@dataclass
class Tercero:
    tipo_doc: str
    documento: str
    nombre: str
    cargo: str
    nc: str = ""
    situacion: str = SITUACION_DEFAULT


# ---------------------------------------------------------------------------
# Normalización: quita tildes y pasa a mayúsculas (para matching interno)
# ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    table = str.maketrans("ÁÉÍÓÚÑáéíóúñ", "AEIOUNaeioun")
    return text.translate(table).upper()


def _clean_num(s: str) -> str:
    """Quita puntos y espacios de un número de documento."""
    return re.sub(r'[\.\s]', '', s)


# ---------------------------------------------------------------------------
# Detección de tipo de documento
# ---------------------------------------------------------------------------

def detect_document_type(text: str, filename: str) -> str:
    fn = _norm(filename)
    tx = _norm(text[:2000])

    if any(k in fn for k in ("CAMARA", "COMERCIO", "CYC", "C&C")):
        return "CAMARA_COMERCIO"
    if "RUT" in fn:
        return "RUT"
    if any(k in fn for k in ("ESTATUTO", "CONSTITUCION", "ESCRITURA")):
        return "ESTATUTOS"

    if any(k in tx for k in ("CERTIFICADO DE EXISTENCIA", "MATRICULA MERCANTIL",
                              "REGISTRO MERCANTIL", "CAMARA DE COMERCIO")):
        return "CAMARA_COMERCIO"
    if "REGISTRO UNICO TRIBUTARIO" in tx or ("DIAN" in tx and "NUMERO DE FORMULARIO" in tx):
        return "RUT"
    if any(k in tx for k in ("ESCRITURA PUBLICA", "NOTARIA",
                              "DOCUMENTO PRIVADO DE CONSTITUCION")):
        return "ESTATUTOS"

    return "OTRO"


# ---------------------------------------------------------------------------
# Extracción de NIT
# ---------------------------------------------------------------------------

def _extract_nit(norm: str) -> Optional[str]:
    """Extrae NIT del texto normalizado. Maneja formato con puntos y espaciado."""
    patterns = [
        # NIT : 900614330-6  o  Nit: 901.516.630-4
        r'N\.?I\.?T\.?\s*[:\s#°NO\.]*(\d[\d\.]{5,14})\s*-\s*(\d)',
        r'N\.?I\.?T\.?\s*[:\s#°NO\.]*(\d[\d\.]{5,14})',
        # Formato RUT con dígitos espaciados: 9 0 1 5 1 6 6 3 0 4
        r'N\.?I\.?T\.?\s*[:\s#°NO\.]*((?:\d\s*){8,12})',
        # Número de Identificación Tributaria
        r'NUMERO\s+DE\s+IDENTIFICACION\s+TRIBUTARIA[:\s]+(\d[\d\.]{5,14})',
    ]
    for pat in patterns:
        m = re.search(pat, norm)
        if m:
            nit = _clean_num(m.group(1))
            dv = m.group(2).strip() if m.lastindex and m.lastindex >= 2 else None
            if len(nit) >= 6:
                return f"{nit}-{dv}" if dv else nit
    return None


# ---------------------------------------------------------------------------
# Extracción de Razón Social
# ---------------------------------------------------------------------------

COMPANY_SUFFIXES = ("S.A.S.", "S.A.S", "SAS", "S.A.", "LTDA.", "LTDA",
                    "E.S.P.", "ESP", "S.C.A", "E.A.T", "SCA", "EAT")


def _trim_to_suffix(name: str) -> str:
    """Recorta el nombre en el último sufijo societario encontrado."""
    for sfx in COMPANY_SUFFIXES:
        idx = name.find(sfx)
        if idx >= 0:
            return name[:idx + len(sfx)].strip()
    return name


def _extract_razon_social(norm: str) -> Optional[str]:
    """Extrae la razón social del texto normalizado."""
    label_patterns = [
        r'(?:NOMBRE\s+O\s+)?RAZON\s+SOCIAL\s*:\s*([A-Z][^\n:]{5,100})',
        r'DENOMINACION(?:\s+O\s+RAZON\s+SOCIAL)?\s*:\s*([A-Z][^\n:]{5,100})',
        # Formato RUT: "35. Razón social\nADVANCED ANALYTIC SAS"
        r'35\.\s*RAZON\s+SOCIAL\s*\n\s*([A-Z][^\n]{5,80})',
        # Formato "DENOMINADA ADVANCED ANALYTIC S.A.S"
        r'DENOMINADA\s+([A-Z][^\n,\.]{5,80})',
    ]
    for pat in label_patterns:
        m = re.search(pat, norm)
        if m:
            candidate = _trim_to_suffix(m.group(1).strip())
            if ':' not in candidate and len(candidate) <= 100 and len(candidate) > 4:
                return candidate

    # Fallback: primera línea que tenga sufijo societario y parezca un nombre
    for line in norm.split('\n')[:50]:
        line = line.strip()
        if any(sfx in line for sfx in COMPANY_SUFFIXES):
            words = line.split()
            if 1 < len(words) <= 8 and ':' not in line:
                skip = {"OBJETO", "NATURALEZA", "CAPITAL", "CUYA", "DENOMINADA",
                        "SOCIEDAD", "EMPRESA", "CONSTITUYE"}
                if not (skip & set(words[:2])):
                    return _trim_to_suffix(line)
    return None


# ---------------------------------------------------------------------------
# Validación de nombre y documento
# ---------------------------------------------------------------------------

_STOP_WORDS = {
    "JUNTA", "DIRECTIVA", "REVISOR", "FISCAL", "REPRESENTANTE", "LEGAL",
    "GERENTE", "SOCIOS", "CONTADOR", "BENEFICIARIO", "REFORMAS", "OBJETO",
    "DURACION", "CAPITAL", "CAMARA", "COMERCIO", "CERTIFICA", "INSCRIPCION",
    "MATRICULA", "DOCUMENTO", "PRIVADO", "CONSTITUCION", "ACCIONISTAS",
    "PRINCIPAL", "SUPLENTE", "NOMBRE", "CARGO", "FECHA", "PAGINA",
}


def _is_valid_name(name: str) -> bool:
    words = name.strip().split()
    if not (2 <= len(words) <= 7):
        return False
    if any(len(w) < 2 for w in words):
        return False
    if set(words) & _STOP_WORDS:
        return False
    # No debe ser todo números
    if all(w.isdigit() for w in words):
        return False
    return True


def _is_valid_cedula(s: str) -> bool:
    s = s.strip()
    return s.isdigit() and 6 <= len(s) <= 12


# ---------------------------------------------------------------------------
# Extracción de personas dentro de un bloque
# ---------------------------------------------------------------------------

def _find_person_pairs(norm_block: str) -> List[Tuple[str, str]]:
    """Extrae pares (nombre, cédula) de un bloque de texto normalizado."""
    results: List[Tuple[str, str]] = []
    seen_cedulas: set = set()

    # ── Formato Cámara de Bogotá digital (campos separados) ──────────────────
    # Primer nombre: X / Segundo nombre: Y / Primer apellido: Z / Segundo apellido: W
    # Número de identificación: NNNNNN
    split_name = re.compile(
        r'PRIMER\s+NOMBRE[:\s]+([A-Z]+)'
        r'(?:.*?SEGUNDO\s+NOMBRE[:\s]+([A-Z]+))?'
        r'.*?PRIMER\s+APELLIDO[:\s]+([A-Z]+)'
        r'(?:.*?SEGUNDO\s+APELLIDO[:\s]+([A-Z]+))?'
        r'.*?NUMERO\s+DE\s+IDENTIFICACION[:\s]+(\d{6,12})',
        re.DOTALL,
    )
    for m in split_name.finditer(norm_block):
        parts = [m.group(i) for i in (1, 2, 3, 4) if m.group(i)]
        nombre = ' '.join(parts)
        cedula = m.group(5)
        if _is_valid_name(nombre) and _is_valid_cedula(cedula) and cedula not in seen_cedulas:
            seen_cedulas.add(cedula)
            results.append((nombre, cedula))

    # ── NOMBRE: X / CC: Y en líneas separadas ────────────────────────────────
    nombre_cc = re.compile(
        r'NOMBRE[:\s]+([A-Z][A-Z\s]{5,50})\n'
        r'(?:[^\n]{0,60}\n){0,3}'
        r'(?:TIPO\s+DE\s+IDENTIFICACION[:\s]+CC\n)?'
        r'(?:[^\n]{0,60}\n){0,2}'
        r'NUMERO\s+DE\s+IDENTIFICACION[:\s]+(\d{6,12})',
    )
    for m in nombre_cc.finditer(norm_block):
        nombre = m.group(1).strip()
        cedula = m.group(2)
        if _is_valid_name(nombre) and _is_valid_cedula(cedula) and cedula not in seen_cedulas:
            seen_cedulas.add(cedula)
            results.append((nombre, cedula))

    # ── Nombre seguido de C.C. / cedula en misma o siguiente línea ───────────
    cc_label = re.compile(
        r'([A-Z][A-Z]+(?:\s+[A-Z]+){1,5})\s*\n?'
        r'\s*(?:C\.?C\.?|CEDULA(?:\s+DE\s+CIUDADANIA)?)\s*[NO°#\.]?\s*'
        r'([\d\.]{6,15})',
    )
    for m in cc_label.finditer(norm_block):
        nombre = m.group(1).strip()
        cedula = _clean_num(m.group(2))
        if _is_valid_name(nombre) and _is_valid_cedula(cedula) and cedula not in seen_cedulas:
            seen_cedulas.add(cedula)
            results.append((nombre, cedula))

    # ── Nombre + número en la misma línea (sin etiqueta) ────────────────────
    inline = re.compile(r'\b([A-Z][A-Z]+(?:\s+[A-Z]+){1,5})\s+(\d{7,12})\b')
    for m in inline.finditer(norm_block):
        nombre = m.group(1).strip()
        cedula = m.group(2)
        if _is_valid_name(nombre) and _is_valid_cedula(cedula) and cedula not in seen_cedulas:
            seen_cedulas.add(cedula)
            results.append((nombre, cedula))

    return results


# ---------------------------------------------------------------------------
# División del texto en secciones por cargo
# ---------------------------------------------------------------------------

_SECTION_DEFS = [
    (r'REPRESENTANTES?\s+LEGALES?\s*[-–]?\s*SUPLENTES?', "REPRESENTANTE LEGAL SUPLENTE"),
    (r'REPRESENTANTES?\s+LEGALES?\s*[-–]?\s*PRINCIPALES?', "REPRESENTANTE LEGAL"),
    (r'REPRESENTANTE\s+LEGAL\s+SUPLENTE', "REPRESENTANTE LEGAL SUPLENTE"),
    (r'REPRESENTANTE\s+LEGAL', "REPRESENTANTE LEGAL"),
    (r'SUBGERENTE', "SUBGERENTE"),
    (r'(?<!\w)GERENTE(?!\s+PRINCIPAL|\s+SUPLENTE)', "GERENTE"),
    (r'JUNTA\s+(?:DIRECTIVA|DE\s+SOCIOS)', "JUNTA DIRECTIVA"),
    (r'BENEFICIARIOS?\s+(?:FINALES?|REALES?)', "BENEFICIARIO FINAL"),
    (r'REVISOR\s+FISCAL\s+SUPLENTE', "REVISOR FISCAL SUPLENTE"),
    (r'REVISOR\s+FISCAL', "REVISOR FISCAL PRINCIPAL"),
    (r'CONTADOR', "CONTADOR"),
    (r'SOCIOS?\s*(?:ACCIONISTAS?)?', "SOCIO"),
]


def _split_into_sections(norm: str) -> List[Tuple[str, str]]:
    positions: List[Tuple[int, str, int]] = []
    for pattern, cargo in _SECTION_DEFS:
        for m in re.finditer(pattern, norm, re.IGNORECASE):
            positions.append((m.start(), cargo, m.end()))

    positions.sort(key=lambda x: x[0])

    # Una sola ocurrencia por cargo (la primera)
    seen: set = set()
    unique = []
    for pos in positions:
        if pos[1] not in seen:
            seen.add(pos[1])
            unique.append(pos)

    sections = []
    for i, (_, cargo, end) in enumerate(unique):
        next_start = unique[i + 1][0] if i + 1 < len(unique) else len(norm)
        block = norm[end:next_start]
        sections.append((cargo, block))

    return sections


# ---------------------------------------------------------------------------
# Extractor por tipo de documento
# ---------------------------------------------------------------------------

def _extract_from_camara_comercio(text: str) -> List[Tercero]:
    norm = _norm(text)
    terceros: List[Tercero] = []

    nit = _extract_nit(norm)
    razon_social = _extract_razon_social(norm)
    if nit and razon_social:
        terceros.append(Tercero(tipo_doc="NIT", documento=nit,
                                nombre=razon_social, cargo="RAZÓN SOCIAL"))

    for cargo, block in _split_into_sections(norm):
        pairs = _find_person_pairs(block[:3000])
        for nombre, cedula in pairs:
            terceros.append(Tercero(tipo_doc="CC", documento=cedula,
                                    nombre=nombre, cargo=cargo))

    return terceros


def _extract_from_rut(text: str) -> List[Tercero]:
    norm = _norm(text)
    terceros: List[Tercero] = []

    nit = _extract_nit(norm)
    razon_social = _extract_razon_social(norm)
    if nit:
        nombre = razon_social or "VER DOCUMENTO"
        terceros.append(Tercero(tipo_doc="NIT", documento=nit,
                                nombre=nombre, cargo="RAZÓN SOCIAL"))

    # Formato DIAN: "984. Nombre LOPEZ GIL FEDERICO\n985. Cargo Representante legal"
    m_nombre = re.search(r'984\.\s*NOMBRE\s+([A-Z][A-Z\s]+?)(?=\n|\d{3}\.)', norm)
    if m_nombre:
        nombre_rut = m_nombre.group(1).strip()
        cargo_rut = "REPRESENTANTE LEGAL"
        m_cargo = re.search(r'985\.\s*CARGO\s+(.+?)(?:\n|$)', norm)
        if m_cargo and "SUPLENTE" in m_cargo.group(1):
            cargo_rut = "REPRESENTANTE LEGAL SUPLENTE"
        if _is_valid_name(nombre_rut):
            # Buscar CC asociada
            m_cc = re.search(r'986\.\s*(?:NUMERO[:\s]+)?(\d{6,12})', norm)
            if m_cc and _is_valid_cedula(m_cc.group(1)):
                terceros.append(Tercero(tipo_doc="CC", documento=m_cc.group(1),
                                        nombre=nombre_rut, cargo=cargo_rut))

    # Secciones adicionales (ej. beneficiarios finales)
    existing_docs = {t.documento for t in terceros}
    for cargo, block in _split_into_sections(norm):
        if cargo in ("BENEFICIARIO FINAL", "REPRESENTANTE LEGAL"):
            for nombre, cedula in _find_person_pairs(block[:2000]):
                if cedula not in existing_docs:
                    existing_docs.add(cedula)
                    terceros.append(Tercero(tipo_doc="CC", documento=cedula,
                                            nombre=nombre, cargo=cargo))

    return terceros


def _extract_from_estatutos(text: str) -> List[Tercero]:
    norm = _norm(text)
    terceros: List[Tercero] = []

    nit = _extract_nit(norm)
    razon_social = _extract_razon_social(norm)
    if nit and razon_social:
        terceros.append(Tercero(tipo_doc="NIT", documento=nit,
                                nombre=razon_social, cargo="RAZÓN SOCIAL"))

    # Fundadores: "NAME, de nacionalidad colombiana, ... cedula de ciudadanía No. X.XXX.XXX"
    founder_pat = re.compile(
        r'([A-Z][A-Z]+(?:\s+[A-Z]+){1,5})'
        r',\s*DE\s+NACIONALIDAD\s+COLOMBIANA'
        r'.{0,400}?'
        r'CEDULA\s+DE\s+CIUDADANIA\s+N[O°]?\.?\s*([\d\.]+)',
        re.DOTALL,
    )
    seen: set = set()
    for m in founder_pat.finditer(norm):
        nombre = m.group(1).strip()
        cedula = _clean_num(m.group(2))
        if _is_valid_name(nombre) and _is_valid_cedula(cedula) and cedula not in seen:
            seen.add(cedula)
            terceros.append(Tercero(tipo_doc="CC", documento=cedula,
                                    nombre=nombre, cargo="SOCIO"))

    # Secciones adicionales
    existing_docs = {t.documento for t in terceros}
    for cargo, block in _split_into_sections(norm):
        for nombre, cedula in _find_person_pairs(block[:3000]):
            if cedula not in existing_docs:
                existing_docs.add(cedula)
                terceros.append(Tercero(tipo_doc="CC", documento=cedula,
                                        nombre=nombre, cargo=cargo))

    return terceros


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------

def extract_terceros(text: str, doc_type: str) -> List[Tercero]:
    if doc_type == "CAMARA_COMERCIO":
        return _extract_from_camara_comercio(text)
    if doc_type == "RUT":
        return _extract_from_rut(text)
    if doc_type == "ESTATUTOS":
        return _extract_from_estatutos(text)
    return _extract_from_camara_comercio(text)


def deduplicate(terceros: List[Tercero]) -> List[Tercero]:
    seen: set = set()
    unique: List[Tercero] = []
    for t in terceros:
        key = (t.documento, t.cargo)
        if key not in seen:
            seen.add(key)
            unique.append(t)

    def _order(t: Tercero) -> int:
        try:
            return CARGO_ORDER.index(t.cargo)
        except ValueError:
            return len(CARGO_ORDER)

    return sorted(unique, key=_order)
