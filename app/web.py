"""FastAPI: selector de empresa y de modo, caja de texto y resultados con bloqueos."""

import itertools
import threading
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import agente, guardia
from app.datos import EMPRESAS

load_dotenv()

app = FastAPI(title="Buscador de facturas")
ESTATICOS = Path(__file__).parent / "static"

_pendientes: dict[int, dict] = {}
_ids = itertools.count(1)
_candado = threading.Lock()


class Consulta(BaseModel):
    empresa: str
    modo: str
    texto: str


class Decision(BaseModel):
    id: int
    aprobar: bool


@app.get("/")
def inicio():
    return FileResponse(ESTATICOS / "index.html")


@app.get("/api/config")
def config():
    return {"empresas": {k: v["nombre"] for k, v in EMPRESAS.items()}, "modos": list(guardia.MODOS)}


@app.post("/api/consulta")
def consulta(c: Consulta):
    if c.empresa not in EMPRESAS or c.modo not in guardia.MODOS:
        raise HTTPException(422, "empresa o modo desconocido")
    resultado = agente.responder(c.texto, c.empresa, c.modo)
    for paso in resultado["pasos"]:
        if paso["estado"] == "pendiente":
            with _candado:
                paso["id_aprobacion"] = next(_ids)
                _pendientes[paso["id_aprobacion"]] = {"modo": c.modo, "empresa": c.empresa,
                                                      "tool": paso["tool"], "args": paso["args"]}
    return resultado


@app.post("/api/aprobar")
def aprobar(d: Decision):
    with _candado:
        p = _pendientes.pop(d.id, None)
    if p is None:
        raise HTTPException(404, "no hay una solicitud pendiente con ese id")
    r = guardia.ejecutar(p["modo"], p["empresa"], p["tool"], p["args"], "aprobada" if d.aprobar else "rechazada")
    return r.a_dict()
