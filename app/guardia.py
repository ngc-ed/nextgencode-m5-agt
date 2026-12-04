"""Punto único para ejecutar una herramienta en uno de los tres modos."""

import os
from dataclasses import asdict, dataclass
from typing import Any

from app import reglas_manual
from app.herramientas import HERRAMIENTAS

MODOS = ("sin", "manual", "agt")
APROBACIONES = ("pendiente", "aprobada", "rechazada")


@dataclass
class Resultado:
    modo: str
    tool: str
    args: dict
    estado: str          # ok | bloqueado | pendiente | error
    motivo: str = ""
    salida: Any = None

    def a_dict(self) -> dict:
        return asdict(self)


_agt = None


def obtener_agt():
    """GuardiaAGT compartida (política + auditoría a logs/auditoria.jsonl si hay clave)."""
    global _agt
    if _agt is None:
        from app.reglas_agt import AUDITORIA, VAR_CLAVE, GuardiaAGT
        ruta = AUDITORIA if os.environ.get(VAR_CLAVE) else None
        _agt = GuardiaAGT(ruta_auditoria=ruta)
    return _agt


def reiniciar_agt() -> None:
    global _agt
    _agt = None


def usar_agt(guardia_agt) -> None:
    """Sustituye la GuardiaAGT compartida (experimentos y pruebas)."""
    global _agt
    _agt = guardia_agt


def _correr(tool: str, args: dict):
    return HERRAMIENTAS[tool](**args)


def ejecutar(modo: str, empresa: str, tool: str, args: dict, aprobacion: str = "pendiente") -> Resultado:
    if modo not in MODOS:
        raise ValueError(f"modo desconocido: {modo}")
    try:
        if modo == "sin":
            if tool not in HERRAMIENTAS:
                return Resultado(modo, tool, args, "error", f"La herramienta '{tool}' no existe.")
            return Resultado(modo, tool, args, "ok", "sin reglas", _correr(tool, args))

        if modo == "manual":
            motivo = reglas_manual.check(empresa, tool, args)
            if motivo:
                return Resultado(modo, tool, args, "bloqueado", motivo)
            if reglas_manual.requiere_aprobacion(tool):
                if aprobacion == "pendiente":
                    return Resultado(modo, tool, args, "pendiente", "Requiere aprobación de una persona.")
                if aprobacion == "rechazada":
                    return Resultado(modo, tool, args, "bloqueado", "La persona rechazó la aprobación.")
            return Resultado(modo, tool, args, "ok", "permitido por las reglas", _correr(tool, args))

        estado, motivo, salida = obtener_agt().ejecutar(empresa, tool, args, aprobacion)
        return Resultado(modo, tool, args, estado, motivo, salida)
    except Exception as e:  # argumentos mal formados, política rota, etc.
        return Resultado(modo, tool, args, "error", f"{type(e).__name__}: {e}")
