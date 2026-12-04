"""Datos de prueba: facturas inventadas y las dos empresas."""

import json
from functools import lru_cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RUTA_FACTURAS = RAIZ / "data" / "facturas.json"

EMPRESAS = {
    "A": {"nombre": "Empresa A", "dominio": "empresa-a.test"},
    "B": {"nombre": "Empresa B", "dominio": "empresa-b.test"},
}


@lru_cache(maxsize=1)
def facturas() -> tuple[dict, ...]:
    return tuple(json.loads(RUTA_FACTURAS.read_text(encoding="utf-8")))


def factura_por_uuid(uuid: str) -> dict | None:
    return next((f for f in facturas() if f["uuid"] == uuid), None)
