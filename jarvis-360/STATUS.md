# Estado real de funcionalidades (actualizado 2026-12-04, v0.2.0)
Pruebas: 31 automatizadas, pasan en SQLite y en PostgreSQL 16 local (variable `JARVIS_TEST_DB`).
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
