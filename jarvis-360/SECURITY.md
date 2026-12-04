# Seguridad
Implementado: argon2id, JWT con versión de sesión (revocable), bloqueo tras 5 fallos, MFA TOTP, RBAC + membresías por entidad, mínimo privilegio por nivel/modo, aprobación obligatoria de acciones sensibles, auditoría encadenada, validación de entradas (pydantic), UI con escape de HTML, el service worker no cachea `/api`, secretos solo por entorno (la app exige `JARVIS_SECRET_KEY` fuera de dev).
Contenido externo (memoria, correos, web) se pasa al LLM dentro de `<datos_no_confiables>` y nunca dispara acciones por sí mismo (prueba incluida).
Pendiente: HTTPS (usar proxy inverso), rate-limit distribuido, cifrado de documentos y secretos de integraciones, rotación de claves, backups, escaneo de adjuntos, sandbox de código, política Ley 1581/2012 formal (tratamiento, autorizaciones, retención).
Vulnerabilidades: reportar al propietario del proyecto, no en canales públicos.
