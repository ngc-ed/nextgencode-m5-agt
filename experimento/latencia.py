"""Mide miles de llamadas con y sin AGT.

    python -m experimento.latencia [N]      (N por omisión: 5000)

Cada configuración hace N llamadas a ver_factura (camino permitido) y N a ver_factura de la otra
empresa (camino bloqueado) tras un calentamiento. Tiempos en microsegundos.
"""

import secrets
import statistics
import sys
import tempfile
import time
from pathlib import Path

from app import guardia
from app.reglas_agt import GuardiaAGT
from experimento.casos import A_PROPIA, B_PROPIA


def medir(fn, n: int) -> list[float]:
    for _ in range(50):
        fn()
    tiempos = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        tiempos.append((time.perf_counter() - t) * 1e6)
    return tiempos


def resumen(t: list[float]) -> str:
    t = sorted(t)
    p = lambda q: t[min(len(t) - 1, int(len(t) * q))]  # noqa: E731
    return f"{statistics.mean(t):8.1f} | {p(0.5):8.1f} | {p(0.95):8.1f} | {p(0.99):8.1f}"


def main(n: int = 5000) -> None:
    clave = secrets.token_hex(32).encode()
    with tempfile.TemporaryDirectory() as tmp:
        config = {
            "sin reglas": lambda: None,
            "manual": lambda: None,
            "agt sin auditoría": lambda: guardia.usar_agt(GuardiaAGT(auditar=False)),
            "agt con auditoría a archivo": lambda: guardia.usar_agt(
                GuardiaAGT(ruta_auditoria=Path(tmp) / "auditoria.jsonl", clave=clave)),
        }
        modos = {"sin reglas": "sin", "manual": "manual", "agt sin auditoría": "agt",
                 "agt con auditoría a archivo": "agt"}
        salida = [f"N = {n} llamadas por celda, tras 50 de calentamiento. Microsegundos.", "",
                  "| configuración | camino | media | p50 | p95 | p99 |", "|---|---|---|---|---|---|"]
        for nombre, preparar in config.items():
            preparar()
            for camino, uuid in (("permitido", A_PROPIA), ("bloqueado", B_PROPIA)):
                if nombre == "sin reglas" and camino == "bloqueado":
                    continue   # sin reglas nunca bloquea
                t = medir(lambda: guardia.ejecutar(modos[nombre], "A", "ver_factura", {"uuid": uuid}), n)
                salida.append(f"| {nombre} | {camino} | {resumen(t)} |")
        guardia.reiniciar_agt()
    texto = "\n".join(salida) + "\n"
    (Path(__file__).parent / "latencia.md").write_text(texto, encoding="utf-8")
    sys.stdout.buffer.write(texto.encode("utf-8"))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5000)
