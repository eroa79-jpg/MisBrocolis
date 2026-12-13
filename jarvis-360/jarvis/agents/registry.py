"""Catálogo de los 18 agentes con estado REAL de implementación (no se presentan pendientes como terminados)."""
OPERATIVA = "operativa y probada"
LIMITADA = "operativa con limitaciones"
CREDENCIALES = "pendiente de credenciales"
PENDIENTE = "pendiente de implementación"

AGENTS = [
    (1, "director_ejecutivo", "Director ejecutivo", OPERATIVA, "Briefing diario y prioridades desde datos del sistema"),
    (2, "abogado_ph", "Abogado experto en PH", LIMITADA, "Control de plazos de PQRS/asuntos jurídicos y borradores de respuesta; SIN análisis normativo automatizado (requiere IA y fuentes oficiales). Skill 01 disponible"),
    (3, "auditor_contratos", "Auditor jurídico de contratos", PENDIENTE, "Skill 02 disponible; falta carga/comparación de documentos"),
    (4, "gerente_ph", "Gerente de PH", LIMITADA, "Expedientes por entidad, unidades, cartera por antigüedad, tareas, alertas y memoria; sin PQRS"),
    (5, "director_financiero", "Director financiero", PENDIENTE, "Falta módulo de datos financieros"),
    (6, "auditor_contable", "Auditor contable", PENDIENTE, "Falta módulo financiero"),
    (7, "secretario_ejecutivo", "Secretario ejecutivo", LIMITADA, "Crea tareas y memoria con política de permisos; sin calendario real"),
    (8, "gestor_correos", "Gestor de correos", CREDENCIALES, "Requiere OAuth Gmail/Microsoft Graph"),
    (9, "gestor_documental", "Gestor documental", PENDIENTE, "Falta almacenamiento cifrado, OCR e indexación"),
    (10, "director_comercial", "Director comercial", PENDIENTE, "Falta CRM y búsqueda web"),
    (11, "investigador", "Investigador", CREDENCIALES, "Requiere proveedor de búsqueda/LLM"),
    (12, "asistente_personal", "Asistente personal", LIMITADA, "Tareas y memoria personales"),
    (13, "mantenimiento", "Director de mantenimiento", PENDIENTE, "Falta inventario de equipos"),
    (14, "asambleas", "Gestor de asambleas y consejos", LIMITADA, "Reuniones, quórum por coeficientes, compromisos, orden del día y borrador de acta; sin votaciones ni convocatorias"),
    (15, "comunicaciones", "Comunicaciones corporativas", CREDENCIALES, "Redacción requiere LLM; envío requiere conectores"),
    (16, "arquitecto_tecnologico", "Arquitecto tecnológico", PENDIENTE, "Sin sandbox de ejecución"),
    (17, "analista_riesgos", "Analista de riesgos", LIMITADA, "Consolida alertas y vencimientos registrados"),
    (18, "auditor_calidad", "Auditor maestro de calidad", LIMITADA, "Verifica que las respuestas citen fuentes y no afirmen sin respaldo"),
]


def matrix():
    return [{"id": i, "key": k, "name": n, "status": s, "notes": t} for i, k, n, s, t in AGENTS]
