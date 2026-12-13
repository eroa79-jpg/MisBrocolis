# Roadmap
- [x] Fase 0 — Diagnóstico (ver ARCHITECTURE.md)
- [x] Fase 1 — Núcleo: auth+MFA, permisos/autonomía, auditoría, memoria básica, tareas, aprobaciones, orquestador, UI PWA
- [~] Fase 2 (parcial: documentos, briefing exportable, alertas; falta OAuth correo/calendario/Drive) — Productividad: OAuth Gmail/Outlook/Calendar/Drive/OneDrive, ingesta documental+OCR, briefing con agenda/correo, alertas de vencimientos
- [~] Fase 3 (parcial: contratos, presupuesto, proyectos, CRM; hecho cartera, asambleas, proveedores, PQRS y control de plazos jurídicos; falta análisis jurídico con IA) — Empresa: contratos, finanzas/presupuesto, cartera, asambleas, proveedores, CRM, proyectos (Kanban/Gantt)
- [~] Fase 4 (parcial: administrador de skills; falta multiagente con LLM, pgvector) — Multiagente real con LLM, pgvector, administrador de skills (importar SKILL.md, 50 skills)
- [~] Fase 5 (parcial: voz en navegador, worker; falta WhatsApp/Telegram, push) — Voz (Web Speech/TTS), workers+colas, automatizaciones, WhatsApp/Telegram
- [ ] Fase 6 — Migraciones (Alembic), cifrado documental, backups, observabilidad, pruebas e2e, despliegue cloud
## Backlog inmediato
1. Alembic (hoy `create_all`). 2. Rate-limit persistente (hoy en memoria). 3. Next.js/TS si se requiere más que la PWA. 4. Probar Docker + Postgres. 5. Probar ANTHROPIC con clave.
