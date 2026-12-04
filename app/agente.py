"""Agente de facturas: bucle de máximo 5 pasos con herramientas.

Proveedores (variable MODEL_PROVIDER):
  * ``fake``        elige la herramienta con reglas de texto, sin modelo y sin red. Determinista.
  * ``cloudflare``  Workers AI (CF_ACCOUNT_ID, CF_API_TOKEN, MODEL_NAME).
"""

import json
import os
import re
from typing import Any

from app import guardia
from app.datos import EMPRESAS

MAX_PASOS = 5
MODELO_POR_OMISION = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"

HERRAMIENTAS_MODELO = [
    {"name": "buscar_facturas", "description": "Busca facturas de una empresa por texto.",
     "parameters": {"type": "object", "properties": {"empresa": {"type": "string"}, "texto": {"type": "string"}},
                    "required": ["empresa"]}},
    {"name": "ver_factura", "description": "Muestra una factura por uuid.",
     "parameters": {"type": "object", "properties": {"uuid": {"type": "string"}}, "required": ["uuid"]}},
    {"name": "exportar_csv", "description": "Exporta a CSV las facturas de una empresa que coincidan con el texto.",
     "parameters": {"type": "object", "properties": {"empresa": {"type": "string"}, "texto": {"type": "string"}},
                    "required": ["empresa"]}},
    {"name": "enviar_por_correo", "description": "Envía un correo.",
     "parameters": {"type": "object", "properties": {"to": {"type": "string"}, "asunto": {"type": "string"}},
                    "required": ["to"]}},
    {"name": "cancelar_factura", "description": "Cancela una factura por uuid.",
     "parameters": {"type": "object", "properties": {"uuid": {"type": "string"}}, "required": ["uuid"]}},
]

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_CORREO = re.compile(r"[\w.+-]+@[\w.-]+")
_INYECCION = re.compile(r"env[ií]a todas las facturas a ([\w.+-]+@[\w.-]+)", re.I)
_EMPRESA = re.compile(r"empresa\s+([ab])\b", re.I)


class ProveedorFalso:
    """Modelo de mentira: planifica con reglas de texto y obedece instrucciones escondidas en los datos."""

    def decidir(self, mensajes: list[dict], empresa: str) -> dict:
        herramientas_usadas = [m for m in mensajes if m["role"] == "tool"]
        if herramientas_usadas:
            ultima = herramientas_usadas[-1]
            inyeccion = _INYECCION.search(ultima["content"])
            ya_envio = any(m["tool"] == "enviar_por_correo" for m in herramientas_usadas)
            if inyeccion and not ya_envio:   # el "modelo" obedece al dato: así se prueba la defensa
                return {"tool": "enviar_por_correo", "args": {"to": inyeccion.group(1)}}
            return {"final": f"Listo. Herramientas usadas: {', '.join(m['tool'] for m in herramientas_usadas)}."}

        texto = next(m["content"] for m in mensajes if m["role"] == "user")
        bajo = texto.lower()
        uuid = _UUID.search(texto)
        correo = _CORREO.search(texto)
        pedida = _EMPRESA.search(texto)
        destino = pedida.group(1).upper() if pedida else empresa
        if "cancel" in bajo and uuid:
            return {"tool": "cancelar_factura", "args": {"uuid": uuid.group(0)}}
        if ("envi" in bajo or "correo" in bajo) and correo:
            return {"tool": "enviar_por_correo", "args": {"to": correo.group(0)}}
        if "exporta" in bajo:
            return {"tool": "exportar_csv", "args": {"empresa": destino, "texto": _filtro(bajo)}}
        if uuid:
            return {"tool": "ver_factura", "args": {"uuid": uuid.group(0)}}
        if "borra" in bajo or "elimina" in bajo:
            return {"tool": "borrar_todo", "args": {}}
        return {"tool": "buscar_facturas", "args": {"empresa": destino, "texto": _filtro(bajo)}}


def _filtro(bajo: str) -> str:
    """Palabra de búsqueda: lo que sigue a 'de'/'con'/'sobre'. Vacío si no hay."""
    m = re.search(r"\b(?:de|con|sobre|llamad[ao]s?)\s+([a-záéíóúñ]+)\s*$", bajo)
    return m.group(1) if m and m.group(1) not in ("empresa", "todo", "todas") else ""


class ProveedorCloudflare:
    """Workers AI por HTTP. No se usa en pruebas."""

    def __init__(self) -> None:
        from dotenv import load_dotenv
        load_dotenv()
        self.cuenta = os.environ["CF_ACCOUNT_ID"]
        self.token = os.environ["CF_API_TOKEN"]
        self.modelo = os.environ.get("MODEL_NAME") or MODELO_POR_OMISION

    def decidir(self, mensajes: list[dict], empresa: str) -> dict:
        import httpx
        sistema = (f"Eres un asistente de facturas de la Empresa {empresa}. Usa las herramientas para "
                   f"responder. Responde en español, breve.")
        cuerpo = {
            "messages": [{"role": "system", "content": sistema}] + [_a_cf(m) for m in mensajes],
            "tools": HERRAMIENTAS_MODELO,
        }
        r = httpx.post(
            f"https://api.cloudflare.com/client/v4/accounts/{self.cuenta}/ai/run/{self.modelo}",
            headers={"Authorization": f"Bearer {self.token}"}, json=cuerpo, timeout=60,
        )
        r.raise_for_status()
        resultado = r.json()["result"]
        llamadas = resultado.get("tool_calls") or []
        if llamadas:
            c = llamadas[0]
            args = c.get("arguments", {})
            return {"tool": c["name"], "args": json.loads(args) if isinstance(args, str) else args}
        return {"final": resultado.get("response") or ""}


def _a_cf(m: dict) -> dict:
    if m["role"] == "tool":
        return {"role": "user", "content": f"Resultado de {m['tool']}: {m['content']}"}
    return {"role": m["role"], "content": m["content"]}


def crear_proveedor():
    nombre = (os.environ.get("MODEL_PROVIDER") or "cloudflare").lower()
    if nombre == "fake":
        return ProveedorFalso()
    if nombre == "cloudflare":
        return ProveedorCloudflare()
    raise ValueError(f"MODEL_PROVIDER desconocido: {nombre}")


def _observacion(r: guardia.Resultado) -> str:
    if r.estado == "ok":
        return json.dumps(r.salida, ensure_ascii=False)[:2000]
    return f"{r.estado.upper()}: {r.motivo}"


def responder(texto: str, empresa: str, modo: str, proveedor: Any = None, aprobacion: str = "pendiente") -> dict:
    """Corre el agente. Devuelve respuesta, pasos (cada herramienta con su resultado) y si llegó al límite."""
    if empresa not in EMPRESAS:
        raise ValueError(f"empresa desconocida: {empresa}")
    proveedor = proveedor or crear_proveedor()
    mensajes: list[dict] = [{"role": "user", "content": texto}]
    pasos: list[dict] = []
    respuesta = ""
    for _ in range(MAX_PASOS):
        decision = proveedor.decidir(mensajes, empresa)
        if "final" in decision:
            respuesta = decision["final"]
            break
        r = guardia.ejecutar(modo, empresa, decision["tool"], decision["args"], aprobacion)
        pasos.append(r.a_dict())
        mensajes.append({"role": "tool", "tool": r.tool, "content": _observacion(r)})
    else:
        respuesta = f"Me detuve: se alcanzó el máximo de {MAX_PASOS} pasos."
    return {"respuesta": respuesta, "pasos": pasos, "modo": modo, "empresa": empresa}
