# Instalación
## Local (sin Docker)
```bash
cd jarvis-360 && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env   # opcional en dev
python -m pytest -q
uvicorn jarvis.api.app:app_factory --factory --port 8000
```
Abrir http://localhost:8000 → primer uso: crear propietario → crear entidades → activar MFA (`POST /api/auth/mfa/setup`) → ajustar autonomía.
## Producción (Docker + Postgres) — sin probar aún
`.env` con `JARVIS_SECRET_KEY`, `POSTGRES_PASSWORD`; `docker compose up --build -d`; publicar solo detrás de HTTPS.
## Automatizaciones
Servicio aparte: `python -m jarvis.worker`. Crear reglas desde la UI (autonomía ≥3).
## iPhone
Abrir la URL HTTPS en Safari → Compartir → "Añadir a pantalla de inicio".
## Conectar datos reales
Hoy: crear entidades/tareas/alertas/memoria desde la UI o API. Gmail, Outlook, Drive, Calendarios: Fase 2 (requiere registrar aplicaciones OAuth en Google Cloud y Microsoft Entra y entregar client id/secret por `.env`). IA: definir `ANTHROPIC_API_KEY`.
## Datos de demostración
No se incluyen datos precargados; para demo, cree una entidad llamada "(ficticio) Edificio Demo" y use datos claramente falsos.
## Backups (manual por ahora)
`pg_dump` diario del contenedor `db`. Automatización: Fase 6.
