"""Administrador de skills: descubre SKILL.md, revisa seguridad, activa/desactiva e importa."""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # jarvis-360/
DIRS = [ROOT / "skills", ROOT.parent / ".claude" / "skills"]
RISKY = [(r"ignore (all |your )?(previous|prior) (instructions|rules)|ignora (tus|las) (reglas|instrucciones)", "alta", "Intento de anular instrucciones"),
         (r"curl[^\n|]*\|\s*(ba)?sh|wget[^\n|]*\|\s*(ba)?sh", "alta", "Descarga y ejecución remota"),
         (r"rm\s+-rf\s+/|mkfs|:\(\)\s*\{", "alta", "Comando destructivo"),
         (r"(api[_-]?key|password|contraseña|token)\s*[:=]\s*['\"]?\w{8,}", "alta", "Posible secreto embebido"),
         (r"https?://\S+", "media", "Contiene URL: verificar el destino"),
         (r"enviar? (todo|toda la informaci[oó]n)|exfiltr", "alta", "Posible fuga de información")]


def parse(text: str) -> tuple[dict, str]:
    m = re.match(r"---\s*\n(.*?)\n---\s*\n?(.*)", text, re.S)
    if not m:
        raise ValueError("Falta el encabezado YAML (--- name/description ---)")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip("'\"")
    if not meta.get("name") or not meta.get("description"):
        raise ValueError("El encabezado requiere 'name' y 'description'")
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-_]{1,60}", meta["name"]):
        raise ValueError("Nombre inválido (minúsculas, números, guiones)")
    return meta, m.group(2)


def review(text: str) -> list[dict]:
    return [{"severity": sev, "issue": why} for pat, sev, why in RISKY if re.search(pat, text, re.I)]


def discover(dirs=None) -> list[dict]:
    out = []
    for d in dirs or DIRS:
        for f in sorted(Path(d).glob("*/SKILL.md")) if Path(d).exists() else []:
            t = f.read_text(encoding="utf-8")
            try:
                meta, body = parse(t)
            except ValueError as e:
                out.append({"name": f.parent.name, "valid": False, "error": str(e), "path": str(f)})
                continue
            out.append({"name": meta["name"], "description": meta["description"], "valid": True, "path": str(f),
                        "sha256": hashlib.sha256(t.encode()).hexdigest()[:16], "findings": review(t), "body_chars": len(body)})
    return out


def self_test(text: str) -> dict:
    """Prueba estructural (no evalúa calidad semántica): encabezado válido, cuerpo con contenido, sin hallazgos altos."""
    meta, body = parse(text)
    f = review(text)
    checks = {"encabezado": True, "cuerpo_util": len(body.strip()) >= 80, "sin_hallazgos_altos": not any(x["severity"] == "alta" for x in f)}
    return {"ok": all(checks.values()), "checks": checks, "findings": f}
