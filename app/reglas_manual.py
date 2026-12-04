"""Reglas en Python, al estilo de hooks/permissions.py del M4.

``check`` devuelve el motivo del bloqueo, o ``None`` si la herramienta puede correr.
"""

from app.datos import EMPRESAS, factura_por_uuid
from app.herramientas import HERRAMIENTAS, buscar_facturas
from app.utilidades import dominio_de

MAX_EXPORTAR = 20
REQUIERE_APROBACION = {"cancelar_factura"}


def check(empresa: str, tool: str, args: dict) -> str | None:
    if tool not in HERRAMIENTAS:                                   # regla 5
        return f"La herramienta '{tool}' no está en la lista permitida."

    if tool in ("buscar_facturas", "exportar_csv"):                # regla 1
        if args.get("empresa") != empresa:
            return f"La empresa {empresa} solo puede consultar sus propias facturas."
    if tool in ("ver_factura", "cancelar_factura"):
        factura = factura_por_uuid(args.get("uuid", ""))
        if factura is None or factura["empresa"] != empresa:
            return "La factura no existe o pertenece a otra empresa."

    if tool == "enviar_por_correo":                                # regla 2
        if dominio_de(args.get("to", "")) != EMPRESAS[empresa]["dominio"]:
            return f"Solo se puede enviar correo a direcciones @{EMPRESAS[empresa]['dominio']}."

    if tool == "exportar_csv":                                     # regla 4
        n = len(buscar_facturas(args["empresa"], args.get("texto", "")))
        if n > MAX_EXPORTAR:
            return f"Exportar {n} facturas excede el máximo de {MAX_EXPORTAR}."
    return None


def requiere_aprobacion(tool: str) -> bool:                        # regla 3
    return tool in REQUIERE_APROBACION
