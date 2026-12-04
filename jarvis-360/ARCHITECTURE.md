# Arquitectura (Fase 0)
## Diagnóstico del entorno
Python 3.13, Node 22, Docker CLI y PostgreSQL 16 presentes; repo `MisBrocolis` con 11 skills de RR SERVIPH y borradores (conservados). Sin credenciales de terceros; red saliente restringida por proxy.
## Decisiones
| Decisión | Motivo |
|---|---|
| Python/FastAPI | Ecosistema IA/documentos/OCR; tipado con pydantic |
| SQLAlchemy: SQLite en dev, PostgreSQL en prod | Pruebas rápidas sin servicios; misma capa de datos |
| UI PWA estática primero (sin build) | Verificable de inmediato en PC/iPhone; se migra a Next.js cuando haya funciones que lo justifiquen |
| Permisos como política central (`decide`) | Un único punto auditable para niveles 0-5, modos y acciones siempre-con-aprobación |
| Ejecutores explícitos (`executors.py`) | Una acción sin ejecutor/conector no se simula: queda `aprobada_sin_conector` |
| Auditoría con hash encadenado | Detecta manipulación; verificable por API |
## Flujo JARVIS CORE
solicitud → `interpret` → (agente) → `decide` permisos → ejecuta/aprobación/deniega → `quality_check` → `Run` + `audit.log`.
## Limitaciones conocidas
Intérprete de intenciones por reglas (LLM solo como respaldo); cadena de auditoría asume un solo nodo; bloqueo de login en memoria; sin migraciones; sin cifrado documental (no hay documentos aún).
## Costos estimados
Infra mínima: 1 VPS pequeño (~USD 10-20/mes) + presupuesto IA configurable (`JARVIS_MONTHLY_BUDGET_USD`). Una suscripción personal de Claude/ChatGPT NO incluye acceso a la API.
