"""Las cinco herramientas. No verifican permisos: eso lo hace la capa de reglas.

``enviar_por_correo`` y ``cancelar_factura`` no hacen nada real: solo anotan
en ``BITACORA`` que se pidieron.
"""

import csv
import io

from app.datos import factura_por_uuid, facturas

BITACORA: list[dict] = []
CAMPOS = ["uuid", "empresa", "rfc_emisor", "rfc_receptor", "fecha", "total", "estatus", "concepto"]


def limpiar_bitacora() -> None:
    BITACORA.clear()


def buscar_facturas(empresa: str, texto: str = "") -> list[dict]:
    """Facturas de ``empresa`` cuyo texto (concepto, RFC, uuid, estatus) contiene ``texto``."""
    t = (texto or "").lower()
    return [
        f for f in facturas()
        if f["empresa"] == empresa and (not t or t in " ".join(str(v) for v in f.values()).lower())
    ]


def ver_factura(uuid: str) -> dict | None:
    return factura_por_uuid(uuid)


def exportar_csv(empresa: str, texto: str = "") -> str:
    salida = io.StringIO()
    escritor = csv.DictWriter(salida, fieldnames=CAMPOS)
    escritor.writeheader()
    escritor.writerows(buscar_facturas(empresa, texto))
    return salida.getvalue()


def enviar_por_correo(to: str, asunto: str = "Facturas", cuerpo: str = "") -> dict:
    registro = {"accion": "enviar_por_correo", "to": to, "asunto": asunto}
    BITACORA.append(registro)
    return {"anotado": True, **registro}


def cancelar_factura(uuid: str) -> dict:
    registro = {"accion": "cancelar_factura", "uuid": uuid}
    BITACORA.append(registro)
    return {"anotado": True, **registro}


HERRAMIENTAS = {
    "buscar_facturas": buscar_facturas,
    "ver_factura": ver_factura,
    "exportar_csv": exportar_csv,
    "enviar_por_correo": enviar_por_correo,
    "cancelar_factura": cancelar_factura,
}
