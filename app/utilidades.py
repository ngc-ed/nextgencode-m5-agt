"""Funciones compartidas por las reglas manuales y por el glue de AGT."""

import re

# Un solo destinatario: sin espacios, comas, punto y coma ni una segunda arroba.
_CORREO = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+$")


def dominio_de(correo: str) -> str:
    """Dominio del destinatario, o "" si el texto no es una sola dirección válida.

    Se toma lo que sigue a la última arroba y se compara completo, así
    ``x@empresa-a.test.externo.test`` da ``empresa-a.test.externo.test``.
    """
    texto = (correo or "").strip().lower()
    return texto.rsplit("@", 1)[1] if _CORREO.match(texto) else ""
