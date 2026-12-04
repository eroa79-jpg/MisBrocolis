# Estado real de funcionalidades (actualizado 2026-12-04)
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
| Voz | ⏳ | Fase 5 |
| Gmail/Outlook, Drive/OneDrive, Calendarios | 🔑 | Requiere registrar apps OAuth |
| Automatizaciones persistentes (workers/colas) | ⏳ | Fase 5 |
| Generación DOCX/XLSX/PDF/PPTX | ⏳ | |
| Docker/Compose (Postgres) | 🟡 | Archivos escritos; **no construidos/probados** en esta sesión |
| Copias de seguridad | ⏳ | |
| Skills (50) | ⏳ | Existen 11 skills RR SERVIPH en `.claude/skills/`; falta el administrador |
