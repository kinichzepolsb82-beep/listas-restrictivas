"""
Few-shot examples para el agente de extracción.
Derivados de documentos reales: Cámara de Comercio, RUT y formularios de vinculación.

Reglas demostradas en los ejemplos:
  1. NIT: siempre con dígito de verificación (900243606-0)
  2. CC: sin ceros a la izquierda (0079600389 → 79600389)
  3. "C.C. No." se normaliza a tipo_doc "CC"
  4. Datos de contacto (teléfono, email, "quien diligencia") NO se extraen
  5. Múltiples personas por documento
  6. Cédulas con dígitos separados por espacios se concatenan
  7. Nombres en múltiples líneas se unen correctamente
"""

EXTRACTION_EXAMPLES = [
    # ── Ejemplo 1: Cámara de Comercio ──────────────────────────────────────────
    # Muestra: NIT con dígito, tabla de representantes, junta directiva
    {
        "input": (
            "CERTIFICADO DE EXISTENCIA Y REPRESENTACIÓN LEGAL\n\n"
            "Razón social: TRANSPORTES FW SAS\n"
            "Sigla: FORWARD CARGO SERVICES SAS\n"
            "Nit: 900243606 0 Administración\n\n"
            "REPRESENTACIÓN LEGAL\n"
            "NOMBRE                        IDENTIFICACIÓN\n"
            "Roberto    Mauricio           C.C. No. 79600389\n"
            "Borras Mantilla\n\n"
            "Julian     Guillermo          C.C. No. 91489133\n"
            "Forero Agudelo\n\n"
            "JUNTA DIRECTIVA - PROPIETARIO\n"
            "NOMBRE                        IDENTIFICACIÓN\n"
            "Luz  Astrid  Valero           C.C. No. 52581896\n"
            "Acevedo"
        ),
        "output": (
            '{"terceros": ['
            '{"tipo_doc": "NIT", "documento": "900243606-0", "nombre": "TRANSPORTES FW SAS", "cargo": "RAZÓN SOCIAL"}, '
            '{"tipo_doc": "CC", "documento": "79600389", "nombre": "ROBERTO MAURICIO BORRAS MANTILLA", "cargo": "REPRESENTANTE LEGAL"}, '
            '{"tipo_doc": "CC", "documento": "91489133", "nombre": "JULIAN GUILLERMO FORERO AGUDELO", "cargo": "REPRESENTANTE LEGAL SUPLENTE"}, '
            '{"tipo_doc": "CC", "documento": "52581896", "nombre": "LUZ ASTRID VALERO ACEVEDO", "cargo": "JUNTA DIRECTIVA"}'
            "]}"
        ),
    },

    # ── Ejemplo 2: Cámara de Comercio — sección Revisor Fiscal ────────────────
    # Muestra: cargo en dos líneas, suplente de Revisor Fiscal
    {
        "input": (
            "REVISOR FISCAL\n"
            "CARGO                  NOMBRE                        IDENTIFICACIÓN\n"
            "Revisor Fiscal         Sandra  Milena  Pacheco        C.C. No. 52918701\n"
            "Suplente               Garcia"
        ),
        "output": (
            '{"terceros": ['
            '{"tipo_doc": "CC", "documento": "52918701", "nombre": "SANDRA MILENA PACHECO GARCIA", "cargo": "REVISOR FISCAL SUPLENTE"}'
            "]}"
        ),
    },

    # ── Ejemplo 3: Formulario de vinculación ───────────────────────────────────
    # Muestra: ignorar "quien diligencia", teléfono y correo; extraer solo NIT
    {
        "input": (
            "FORMULARIO DE VINCULACIÓN DE TERCEROS\n\n"
            "Razón Social: TRANSPORTES FW S.A.S\n"
            "Nit: 900243606\n"
            "Nombre de quien diligencia la información: JULIAN GUILLERMO FORERO AGUDELO\n"
            "Número telefónico de contacto: 3202092063\n"
            "Correo de contacto: GERENCIACOMERCIAL@FWCARGO.COM"
        ),
        "output": (
            '{"terceros": ['
            '{"tipo_doc": "NIT", "documento": "900243606-0", "nombre": "TRANSPORTES FW SAS", "cargo": "RAZÓN SOCIAL"}'
            "]}"
        ),
    },

    # ── Ejemplo 4: Fichas individuales con ceros a la izquierda ───────────────
    # Muestra: dígitos separados por espacios, ceros iniciales en CC, múltiples roles
    {
        "input": (
            "REPRESENTACIÓN LEGAL\n"
            "Tipo de documento: Cédula de Ciudadanía\n"
            "Número de identificación: 0 7 9 6 0 0 3 8 9\n"
            "II. Representación: REPRE LEGAL\n"
            "Apellidos: BORRAS MANTILLA\n"
            "Primer nombre: ROBERTO   Otros nombres: MAURICIO\n\n"
            "Tipo de documento: Cédula de Ciudadanía\n"
            "Número de identificación: 0 9 1 4 8 9 1 3 3\n"
            "II. Representación: REPRE LEGAL SUP.\n"
            "Apellidos: FORERO AGUDELO\n"
            "Primer nombre: JULIAN   Otros nombres: GUILLERMO\n\n"
            "REVISOR FISCAL\n"
            "Tipo de documento: Cédula de Ciudadanía\n"
            "Número de identificación: 0 5 2 9 1 8 7 0 1\n"
            "Sociedades y firmas designadas: REVISOR FISCAL - SUPLENTE\n"
            "Apellidos: PACHECO GARCIA\n"
            "Primer nombre: SANDRA   Otros nombres: MILENA"
        ),
        "output": (
            '{"terceros": ['
            '{"tipo_doc": "CC", "documento": "79600389", "nombre": "ROBERTO MAURICIO BORRAS MANTILLA", "cargo": "REPRESENTANTE LEGAL"}, '
            '{"tipo_doc": "CC", "documento": "91489133", "nombre": "JULIAN GUILLERMO FORERO AGUDELO", "cargo": "REPRESENTANTE LEGAL SUPLENTE"}, '
            '{"tipo_doc": "CC", "documento": "52918701", "nombre": "SANDRA MILENA PACHECO GARCIA", "cargo": "REVISOR FISCAL SUPLENTE"}'
            "]}"
        ),
    },
]
