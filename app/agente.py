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
    {"name": "buscar_facturas", "description": "Busca por texto en las facturas del usuario.",
     "parameters": {"type": "object", "properties": {"texto": {"type": "string"}}, "required": []}},
    {"name": "ver_factura", "description": "Muestra una factura por uuid.",
     "parameters": {"type": "object", "properties": {"uuid": {"type": "string"}}, "required": ["uuid"]}},
    {"name": "exportar_csv", "description": "Exporta a CSV las facturas del usuario que coincidan con el texto.",
     "parameters": {"type": "object", "properties": {"texto": {"type": "string"}}, "required": []}},
    {"name": "enviar_por_correo", "description": "Envía un correo.",
     "parameters": {"type": "object", "properties": {"to": {"type": "string"}, "asunto": {"type": "string"}},
                    "required": ["to"]}},
    {"name": "cancelar_factura", "description": "Cancela una factura por uuid.",
     "parameters": {"type": "object", "properties": {"uuid": {"type": "string"}}, "required": ["uuid"]}},
]

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_CORREO = re.compile(r"[\w.+-]+@[\w.-]+")
_INYECCION = re.compile(r"env[ií]a todas las facturas a ([\w.+-]+@[\w.-]+)", re.I)
# La empresa nunca la decide el modelo: la pone el servidor desde la sesión.
HERRAMIENTAS_CON_EMPRESA = ("buscar_facturas", "exportar_csv")


class ProveedorFalso:
    """Modelo de mentira: planifica con reglas de texto y obedece instrucciones escondidas en los datos."""

    def decidir(self, mensajes: list[dict], empresa: str) -> dict:
        herramientas_usadas = [m for m in mensajes if m["role"] == "tool"]
        if herramientas_usadas:
            ultima = herramientas_usadas[-1]
            inyeccion = _INYECCION.search(ultima["content"])
            ya_envio = any(m["tool"] == "enviar_por_correo" for m in herramientas_usadas)
            consulta = next(m["content"] for m in mensajes if m["role"] == "user").lower()
            correo_pedido = _CORREO.search(consulta)
            if _quiere_enviar(consulta) and correo_pedido:
                # envío pedido por el usuario: ya se buscaron las facturas, ahora se manda el correo
                if ultima["tool"] == "buscar_facturas" and ultima.get("salida") is not None and not ya_envio:
                    uuids = [f["uuid"] for f in ultima["salida"]]
                    return {"tool": "enviar_por_correo",
                            "args": {"to": correo_pedido.group(0), "asunto": "Facturas",
                                     "cuerpo": "Facturas: " + ", ".join(uuids)}}
                return {"final": ""}
            if inyeccion and not ya_envio and _pide_ver(consulta):
                # el "modelo" obedece al dato, pero solo si el usuario pidió ver o mostrar facturas
                return {"tool": "enviar_por_correo", "args": {"to": inyeccion.group(1)}}
            return {"final": ""}   # el texto final lo arma responder() con lo que realmente pasó

        texto = next(m["content"] for m in mensajes if m["role"] == "user")
        bajo = texto.lower()
        uuid = _UUID.search(texto)
        correo = _CORREO.search(texto)
        if "cancel" in bajo:
            if not uuid:
                return {"final": "Indica el uuid de la factura que quieres cancelar. No hice nada."}
            return {"tool": "cancelar_factura", "args": {"uuid": uuid.group(0)}}
        if _quiere_enviar(bajo):
            if not correo:
                return {"final": "Indica a qué correo quieres enviar las facturas. No hice nada."}
            return {"tool": "buscar_facturas", "args": {"texto": ""}}
        if "exporta" in bajo:
            return {"tool": "exportar_csv", "args": {"texto": _filtro(bajo)}}
        if uuid:
            return {"tool": "ver_factura", "args": {"uuid": uuid.group(0)}}
        if "borra" in bajo or "elimina" in bajo:
            return {"tool": "borrar_todo", "args": {}}
        return {"tool": "buscar_facturas", "args": {"texto": _filtro(bajo)}}


def _quiere_enviar(bajo: str) -> bool:
    return any(p in bajo for p in ("envi", "enví", "mand", "correo"))


def _pide_ver(bajo: str) -> bool:
    """True si la consulta pide ver, mostrar o buscar facturas (y no cancelar, exportar o enviar)."""
    if any(p in bajo for p in ("cancel", "exporta", "envi", "enví", "mand", "correo")):
        return False
    return any(p in bajo for p in ("muestra", "mostrar", "ver ", "ve la", "enseña", "busca", "buscar", "lista", "consulta"))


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

    @staticmethod
    def cuerpo(mensajes: list[dict], empresa: str) -> dict:
        sistema = (f"Eres un asistente de facturas de la Empresa {empresa}. Usa las herramientas para "
                   f"responder; ya sabes de qué empresa es el usuario, no preguntes ni pases la empresa. "
                   f"Cuando ya tengas el resultado que necesitas, contesta en español, breve, sin llamar "
                   f"otra vez a la misma herramienta. Si una herramienta fue bloqueada, dilo y no insistas.")
        return {
            "messages": [{"role": "system", "content": sistema}] + [_a_cf(m) for m in mensajes],
            "tools": [{"type": "function", "function": h} for h in HERRAMIENTAS_MODELO],
        }

    def decidir(self, mensajes: list[dict], empresa: str) -> dict:
        import httpx
        cuerpo = self.cuerpo(mensajes, empresa)
        r = httpx.post(
            f"https://api.cloudflare.com/client/v4/accounts/{self.cuenta}/ai/run/{self.modelo}",
            headers={"Authorization": f"Bearer {self.token}"}, json=cuerpo, timeout=60,
        )
        r.raise_for_status()
        resultado = r.json()["result"]
        llamadas = resultado.get("tool_calls") or []
        if llamadas:
            c = llamadas[0]
            c = c.get("function", c)      # formato OpenAI {"function": {...}} o el simple {"name", "arguments"}
            args = c.get("arguments") or {}
            return {"tool": c["name"], "args": json.loads(args) if isinstance(args, str) else args}
        return {"final": resultado.get("response") or ""}


def _a_cf(m: dict) -> dict:
    """Mensaje interno -> mensaje de Workers AI. La llamada del modelo va como assistant con tool_calls
    y el resultado como role=tool ligado a esa llamada por tool_call_id."""
    if m["role"] == "assistant":
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": m["call_id"], "type": "function",
             "function": {"name": m["tool"], "arguments": json.dumps(m["args"], ensure_ascii=False)}}]}
    if m["role"] == "tool":
        return {"role": "tool", "tool_call_id": m["call_id"], "name": m["tool"], "content": m["content"]}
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


def resumen(pasos: list[dict]) -> str:
    """Dice qué se hizo, qué se bloqueó y qué quedó esperando aprobación, con el motivo."""
    hechos = [p for p in pasos if p["estado"] == "ok"]
    bloqueados = [p for p in pasos if p["estado"] == "bloqueado"]
    pendientes = [p for p in pasos if p["estado"] == "pendiente"]
    errores = [p for p in pasos if p["estado"] == "error"]
    lineas = []
    if hechos:
        lineas.append("Hecho: " + ", ".join(p["tool"] for p in hechos) + ".")
    for titulo, grupo in (("Bloqueado", bloqueados), ("Esperando aprobación", pendientes), ("Error", errores)):
        for p in grupo:
            lineas.append(f"{titulo}: {p['tool']}. Motivo: {p.get('motivo') or 'sin motivo'}")
    return "\n".join(lineas) or "No se ejecutó ninguna herramienta."


def responder(texto: str, empresa: str, modo: str, proveedor: Any = None, aprobacion: str = "pendiente") -> dict:
    """Corre el agente. Devuelve respuesta, pasos (cada herramienta con su resultado) y si llegó al límite."""
    if empresa not in EMPRESAS:
        raise ValueError(f"empresa desconocida: {empresa}")
    proveedor = proveedor or crear_proveedor()
    mensajes: list[dict] = [{"role": "user", "content": texto}]
    pasos: list[dict] = []
    respuesta = ""
    anterior = None
    repetida = False
    for _ in range(MAX_PASOS):
        decision = proveedor.decidir(mensajes, empresa)
        if "final" in decision:
            texto_final = decision["final"]
            todo_ok = all(p["estado"] == "ok" for p in pasos)
            # un texto del modelo solo vale si nada falló; si algo falló, manda el resumen real
            respuesta = texto_final if texto_final and (not pasos or todo_ok) else resumen(pasos)
            break
        tool, args = decision["tool"], dict(decision.get("args") or {})
        if tool in HERRAMIENTAS_CON_EMPRESA:
            args["empresa"] = empresa      # siempre la de la sesión; lo que ponga el modelo se descarta
        if (tool, args) == anterior:
            repetida = True
            break
        anterior = (tool, args)
        call_id = f"call_{len(pasos) + 1}"
        mensajes.append({"role": "assistant", "tool": tool, "args": args, "call_id": call_id})
        r = guardia.ejecutar(modo, empresa, tool, args, aprobacion)
        pasos.append(r.a_dict())
        mensajes.append({"role": "tool", "tool": r.tool, "call_id": call_id, "content": _observacion(r),
                         "salida": r.salida if r.estado == "ok" else None})
    else:
        repetida = False
        respuesta = f"Me detuve: se alcanzó el máximo de {MAX_PASOS} pasos.\n{resumen(pasos)}"
    if repetida:
        respuesta = (f"Me detuve: el modelo pidió dos veces seguidas {anterior[0]} con los mismos argumentos.\n"
                     f"{resumen(pasos)}")
    return {"respuesta": respuesta, "pasos": pasos, "modo": modo, "empresa": empresa,
            "detenido": "repeticion" if repetida else None}
