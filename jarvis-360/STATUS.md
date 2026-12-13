# Estado real de funcionalidades (actualizado 2026-12-04, v0.4.0)
Pruebas: 41 automatizadas, pasan en SQLite y en PostgreSQL 16 local (variable `JARVIS_TEST_DB`).
Clasificación: ✅ operativa y probada · 🟡 con limitaciones · 🔑 pendiente de credenciales · 🛠 en desarrollo · ⏳ pendiente · ⛔ no viable en el entorno actual

| Funcionalidad | Estado | Notas |
|---|---|---|
| Autenticación (argon2, JWT, bloqueo por intentos, revocación de sesiones) | ✅ | tests/test_core.py |
| MFA TOTP | ✅ | Compatible con apps autenticadoras |
| Entidades múltiples y aislamiento por membresía | ✅ | Probado entre usuarios |
| Niveles de autonomía 0-5, modos, acciones siempre-con-aprobación | ✅ | `permissions.py` |
| Bandeja de aprobaciones | ✅ | Aprobada sin ejecutor => `aprobada_sin_conector` (no se simula) |
| Auditoría con cadena de hashes + verificación | ✅ | Detecta alteración |
| Tareas, alertas, briefing diario (desde datos propios) | ✅ | Sin correo/calendario aún (se indica en el briefing) |
| Memoria persistente (alta, búsqueda, borrado, exportación) | 🟡 | Búsqueda por palabras clave; pgvector pendiente |
| Orquestador (órdenes en español: día, vencidos, riesgos, aprobaciones, crear tarea, recordar, buscar memoria) | 🟡 | Intérprete por reglas; resto de órdenes requieren LLM |
| Enrutador de modelos + presupuesto mensual | 🔑 | Solo Claude vía `ANTHROPIC_API_KEY`; **sin probar con clave real** |
| OpenAI / Gemini / modelo local | ⏳ | |
| 18 agentes | 🟡 | 1 operativo, 5 con limitaciones, 12 pendientes/credenciales (GET /api/agents) |
| PWA (computador/iPhone) con login, comandos, tareas, aprobaciones | 🟡 | Vanilla JS; Next.js previsto. Verificada con Chromium; no probada en iPhone |
| Gmail/Outlook, Drive/OneDrive, Calendarios | 🔑 | Requiere registrar apps OAuth |
| PPTX | ⏳ | |
| PostgreSQL 16 | ✅ | Suite completa pasa contra Postgres local |
| Docker/Compose | 🟡 | Archivos escritos; **imagen no construida** (sin daemon Docker en esta sesión) |
| Copias de seguridad | ⏳ | |
| Contratos + vencimientos + alerta automática con preaviso | ✅ | Sin duplicados de alertas |
| Documentos: carga validada, cifrado Fernet en reposo, extracción (txt/md/csv/json/docx/xlsx/pdf), duplicados por hash, búsqueda con documento+página+fragmento | 🟡 | Sin OCR (PDF escaneado avisa), sin antivirus, búsqueda por palabras (no semántica) |
| Generación DOCX/XLSX/PDF/CSV/MD con validación + exportar briefing | ✅ | Sin plantillas con logo/firma aún |
| Presupuesto: líneas, desviaciones, alerta automática | 🟡 | Datos ingresados a mano; sin conexión a contabilidad |
| Proyectos con Kanban | 🟡 | Sin Gantt/dependencias |
| CRM de oportunidades | 🟡 | Sin búsqueda automática de convocatorias |
| Automatizaciones (contratos, tareas vencidas, desviaciones, briefing): historial, auto-desactivación tras 3 fallos, worker independiente | 🟡 | Intervalos fijos; sin disparadores por correo/webhook; worker probado solo por arranque + pruebas de `run_due` |
| Búsqueda universal | ✅ | Con aislamiento por entidad |
| Administrador de skills: descubrir (11 existentes), revisión de seguridad, importar SKILL.md, activar/desactivar | 🟡 | Activar no inyecta la skill en agentes (requiere LLM); catálogo 11/50 |
| Voz: dictado (Web Speech) + lectura en voz alta, indicador de micrófono, solo al pulsar | 🟡 | **No probada** (sin micrófono en Chromium headless); depende del navegador, limitada en iOS; sin palabra de activación |
| Interfaz estilo HUD Iron Man (reactor de arco animado, paneles biselados, reloj, el reactor cambia a oro al dictar) | ✅ | Verificada en Chromium (capturas); respeta "reducir movimiento". Sin probar en iPhone |
| Membrete/logo/pie y bloque de firma autorizada en Word y PDF; PowerPoint (PPTX) | 🟡 | Firma = bloque de texto con nombre y cargo (solo propietario/admin y a petición); **no es firma electrónica con validez legal** |
| Unidades y coeficientes (alerta si no suman 100) | ✅ | |
| Cartera por antigüedad (al día, 1-30, 31-60, 61-90, +90), registro de pagos, alerta automática | 🟡 | Solo registros cargados; sin intereses de mora ni conexión contable |
| Asambleas/consejos: reuniones, quórum por coeficientes, compromisos (→ tareas), orden del día y borrador de acta (docx/pdf/pptx/md) | 🟡 | El umbral de quórum lo fija el usuario (verificar Ley 675 y reglamento); sin votaciones, convocatorias ni transcripción; el acta es borrador |
| Proveedores con calificación | 🟡 | Sin evaluación de desempeño automática |
| PQRS: radicación con plazo definido por el usuario (hábiles sin festivos o calendario), seguimiento, registro de respuesta, borrador de respuesta (sin firma) | 🟡 | **No asume plazos legales**; no envía respuestas; festivos no considerados |
| Asuntos jurídicos (tutelas, procesos, recursos, requerimientos, cobro jurídico) con próximos plazos y alertas automáticas | 🟡 | Solo control de plazos; **sin análisis normativo ni jurisprudencia** (requiere IA + fuentes oficiales); no presenta documentos |
