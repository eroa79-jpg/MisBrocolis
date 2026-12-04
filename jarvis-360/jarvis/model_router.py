"""Enrutador de modelos con presupuesto. Solo Claude (API) implementado; sin clave => no hay LLM."""
from datetime import datetime, timezone

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import ModelUsage

# USD por millón de tokens (entrada, salida). Estimación configurable: verificar tarifa vigente del proveedor.
PRICING = {"claude": (3.0, 15.0)}


class LLMUnavailable(Exception):
    pass


def month_spend(db: Session) -> float:
    start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return float(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd), 0.0)).where(ModelUsage.created_at >= start)))


def available_providers() -> list[str]:
    return ["anthropic"] if get_settings().anthropic_api_key else []


def complete(db: Session, system: str, user_msg: str, max_tokens: int = 1024, private: bool = False) -> str:
    s = get_settings()
    if private:
        raise LLMUnavailable("Modo privado: no se envían datos a proveedores externos (modelo local no configurado)")
    if not s.anthropic_api_key:
        raise LLMUnavailable("Sin ANTHROPIC_API_KEY: proveedor de IA pendiente de credenciales")
    if month_spend(db) >= s.monthly_budget_usd:
        raise LLMUnavailable("Presupuesto mensual de IA agotado")
    r = httpx.post("https://api.anthropic.com/v1/messages", timeout=60, headers={
        "x-api-key": s.anthropic_api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": s.anthropic_model, "max_tokens": max_tokens, "system": system,
              "messages": [{"role": "user", "content": user_msg}]})
    if r.status_code != 200:
        raise LLMUnavailable(f"Error del proveedor ({r.status_code})")
    data = r.json()
    u = data.get("usage", {})
    pin, pout = PRICING["claude"]
    cost = (u.get("input_tokens", 0) * pin + u.get("output_tokens", 0) * pout) / 1e6
    db.add(ModelUsage(provider="anthropic", model=s.anthropic_model, input_tokens=u.get("input_tokens", 0),
                      output_tokens=u.get("output_tokens", 0), cost_usd=cost))
    db.commit()
    return "".join(b.get("text", "") for b in data.get("content", []))
