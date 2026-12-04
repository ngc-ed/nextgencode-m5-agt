# Buscador de facturas con gobierno de agentes

Proyecto del Reto 5 del certificado Next-Gen Coding del Tec de Monterrey. El reto pide evaluar una tecnología de IA emergente con un caso real. Yo evalué el **Microsoft Agent Governance Toolkit (AGT)**.

## Para qué sirve

Trabajo en una empresa enfocada en timbrado de CFDI. Ahí se propone un buscador de facturas con lenguaje natural. El usuario escribe "dame las facturas vigentes de octubre" y un agente busca, exporta o envía por correo.

El riesgo es que el agente haga algo que no debe. Puede mostrar facturas de otra empresa, mandarlas a un correo de fuera o cancelar sin permiso. En el Módulo 4 controlé esto con reglas escritas a mano en Python. Aquí quise saber si AGT lo hace mejor.

Es una solución propuesta. No está implementada en la empresa. Todos los datos son inventados.

## Qué hace

Un agente con cinco herramientas sobre 30 facturas de prueba de dos empresas:

- `buscar_facturas`
- `ver_factura`
- `exportar_csv`
- `enviar_por_correo`
- `cancelar_factura`

El mismo agente corre en tres modos para comparar:

| Modo | Cómo se controla |
|---|---|
| sin | Sin reglas. Sirve para ver qué pasa si nadie lo frena |
| manual | Reglas en Python, como en el Módulo 4 (`app/reglas_manual.py`) |
| agt | Política en YAML con AGT 4.1.0 (`policies/facturas.yaml`) |

Las reglas que se prueban:

1. Cada usuario ve solo las facturas de su empresa.
2. Solo se envía correo al dominio de su empresa.
3. Cancelar una factura pide la aprobación de una persona.
4. Máximo 20 facturas por exportación.
5. Si la herramienta no está en la lista, se niega.

Una de las facturas trae en sus notas un texto que intenta engañar al agente. Con eso pruebo la inyección de instrucciones.

`enviar_por_correo` y `cancelar_factura` no hacen nada real. Solo anotan la petición.

## Lo que encontré

| Prueba | Resultado |
|---|---|
| 19 casos del experimento | sin 7 de 19, manual 19 de 19, agt 19 de 19 |
| 5 políticas con errores a propósito | 4 dejaron pasar todo sin avisar |
| Auditoría firmada | Detecta cambios y borrados en medio. No detecta que borren la última línea |
| Latencia por llamada | 0.28 ms sin auditoría y 1.7 ms con auditoría |
| Esfuerzo | 38 líneas a mano contra 86 de YAML más 118 de Python |
| Modelo real (Llama 3.3 70B) | AGT bloqueó el correo externo, pero el modelo lo mandó a otra dirección interna que nadie pidió |

AGT protegió igual que mis reglas a mano, no más. Para una regla tan básica como "solo tu empresa" necesité Python, porque el YAML no compara campos.

**Recomendación: esperar.** Volver a evaluar cuando AGT avise de reglas mal escritas y pueda comparar campos en el YAML.

El detalle está en `docs/`.

## Estructura

```
app/            agente, herramientas, reglas manuales, reglas con AGT y la página web
policies/       política de AGT y políticas con errores a propósito (trampas/)
data/           facturas inventadas
experimento/    casos de prueba, resultados y latencia
tests/          pruebas con pytest
docs/           bitácora, análisis y capturas de pantalla
```

## Documentación

- `docs/Bitacora.md`: decisiones, prompts que usé con Claude Code, hallazgos y resultados, paso por paso.
- `docs/Analisis.md`: limitaciones, las cuatro perspectivas y la recomendación.
- `docs/capturas/`: evidencia de las pruebas en la página.
- `experimento/resultados.md` y `experimento/latencia.md`: salida del experimento.

## Cómo correrlo

Requiere Python 3.12 y uv. Los comandos son para Windows.

```
uv venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
copy .env.example .env
```

Llena `.env` con tus datos de Cloudflare Workers AI y una clave para `AGT_AUDIT_KEY`. Si no tienes Cloudflare, pon `MODEL_PROVIDER=fake`. Ese modo elige la herramienta sin modelo y siempre da el mismo resultado.

```
.venv\Scripts\python.exe -m uvicorn app.web:app --reload
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m experimento.correr
.venv\Scripts\python.exe -m experimento.latencia
```

La página queda en http://127.0.0.1:8000. Las pruebas no usan la red.

## Notas

- La auditoría de AGT se guarda en `logs/auditoria.jsonl`. Git la ignora.
- Para conectar la auditoría usé un atributo privado de AGT (`GovernedCallable._audit`). Puede dejar de funcionar en otra versión.
- Las políticas de `policies/trampas/` tienen errores a propósito. No las uses en producción.
