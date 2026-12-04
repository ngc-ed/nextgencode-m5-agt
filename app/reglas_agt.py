"""Glue entre la app y AGT 4.1.0 (agentmesh.governance.govern).

Lo que AGT no hace por sí solo y aquí resuelve Python (ver experimento/resultados.md):
  * armar el contexto que ven las condiciones (user, alcance, mail.domain, export.count);
  * la aprobación "pendiente" (el ApprovalHandler de AGT es síncrono: devuelve sí o no);
  * guardar la auditoría en disco: ``govern`` crea ``AuditLog()`` sin sink, así que se
    reemplaza ``GovernedCallable._audit`` (ATRIBUTO PRIVADO, puede romperse en otra versión).
"""

import os
import threading
import warnings
from pathlib import Path
from typing import Any

with warnings.catch_warnings():
    warnings.filterwarnings("ignore", message="agentmesh-platform is deprecated")
    from agentmesh.governance import AuditLog, GovernanceDenied, govern
    from agentmesh.governance.approval import ApprovalDecision, ApprovalHandler
    from agentmesh.governance.audit_backends import FileAuditSink

from app.datos import RAIZ, factura_por_uuid
from app.herramientas import HERRAMIENTAS, buscar_facturas
from app.utilidades import dominio_de

POLITICA = RAIZ / "policies" / "facturas.yaml"
AUDITORIA = RAIZ / "logs" / "auditoria.jsonl"
VAR_CLAVE = "AGT_AUDIT_KEY"


class ManejadorAprobacion(ApprovalHandler):
    """Decide según ``self.modo``: "pendiente" (default), "aprobada" o "rechazada"."""

    def __init__(self) -> None:
        self._local = threading.local()

    def usar(self, modo: str) -> None:
        self._local.modo = modo
        self._local.estado = None

    @property
    def estado(self) -> str | None:
        return getattr(self._local, "estado", None)

    def request_approval(self, request) -> ApprovalDecision:
        modo = getattr(self._local, "modo", "pendiente")
        self._local.estado = modo
        if modo == "aprobada":
            return ApprovalDecision(approved=True, approver="persona:contador", reason="aprobada")
        if modo == "rechazada":
            return ApprovalDecision(approved=False, approver="persona:contador", reason="rechazada")
        return ApprovalDecision(approved=False, approver="pendiente:cola", reason="esperando aprobación")


def instalar_auditoria(gobernado, ruta: Path, clave: bytes) -> FileAuditSink:
    """Conecta un FileAuditSink. Depende del atributo privado ``_audit`` de AGT 4.1.0."""
    sink = FileAuditSink(ruta, secret_key=clave)
    gobernado._audit = AuditLog(sink=sink)
    return sink


def clave_desde_entorno() -> bytes:
    valor = os.environ.get(VAR_CLAVE, "")
    if not valor:
        raise RuntimeError(f"Define {VAR_CLAVE} (clave HMAC de la auditoría) en el entorno o en .env.")
    return valor.encode("utf-8")


class GuardiaAGT:
    def __init__(self, politica: Path | str = POLITICA, *, auditar: bool = True,
                 ruta_auditoria: Path | str | None = None, clave: bytes | None = None) -> None:
        self.aprobacion = ManejadorAprobacion()
        self._gov = govern(self._despachar, policy=str(politica), approval_handler=self.aprobacion, audit=auditar)
        self.sink: FileAuditSink | None = None
        if auditar and ruta_auditoria is not None:
            ruta = Path(ruta_auditoria)
            ruta.parent.mkdir(parents=True, exist_ok=True)
            self.sink = instalar_auditoria(self._gov, ruta, clave or clave_desde_entorno())

    @staticmethod
    def _despachar(action: str, args: dict | None = None, **_contexto: Any) -> Any:
        """Función gobernada: solo corre si la política permite la llamada."""
        return HERRAMIENTAS[action](**(args or {}))

    @property
    def auditoria(self) -> AuditLog | None:
        return self._gov.audit_log

    @staticmethod
    def contexto(empresa: str, tool: str, args: dict) -> dict:
        """Contexto que ven las condiciones. Todo lo no-argumento lo calcula Python."""
        ctx: dict[str, Any] = {"action": tool, "args": dict(args), "user": {"empresa": empresa}}
        if tool in ("buscar_facturas", "exportar_csv"):
            ctx["alcance"] = {"empresa": args.get("empresa", "")}
        elif tool in ("ver_factura", "cancelar_factura"):
            f = factura_por_uuid(args.get("uuid", ""))
            ctx["alcance"] = {"empresa": f["empresa"] if f else "desconocida"}
        elif tool == "enviar_por_correo":
            ctx["mail"] = {"domain": dominio_de(args.get("to", ""))}
        if tool == "exportar_csv":
            ctx["export"] = {"count": len(buscar_facturas(args.get("empresa", ""), args.get("texto", "")))}
        return ctx

    def evaluar(self, ctx: dict, aprobacion: str = "pendiente") -> tuple[str, str, Any]:
        """Devuelve (estado, motivo, salida). estado: ok | bloqueado | pendiente."""
        self.aprobacion.usar(aprobacion)
        try:
            salida = self._gov(**ctx)
        except GovernanceDenied as e:
            d = e.decision
            estado = "pendiente" if self.aprobacion.estado == "pendiente" else "bloqueado"
            motivo = "Requiere aprobación de una persona." if estado == "pendiente" else (
                d.reason or "denegado")
            return estado, motivo, None
        return "ok", "permitido por la política", salida

    def ejecutar(self, empresa: str, tool: str, args: dict, aprobacion: str = "pendiente"):
        return self.evaluar(self.contexto(empresa, tool, args), aprobacion)
