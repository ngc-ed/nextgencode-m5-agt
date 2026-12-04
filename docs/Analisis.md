# Análisis y recomendación · AGT para el buscador de facturas

Este análisis es la base de la sección 4 del reporte de Word.

## 1. Clasificación de las limitaciones

Uso el marco de la clase: irrelevante, mitigable o bloqueante. El contexto es un buscador de facturas para varias empresas, con datos fiscales y RFC.

| # | Limitación encontrada | Evidencia | Clasificación | Por qué |
|---|---|---|---|---|
| 1 | Una regla mal escrita falla abierta y AGT no avisa | 4 de 5 trampas dejaron pasar lo que debían bloquear | Mitigable, con costo alto | Se controla escribiendo las reglas en positivo, negando por omisión y con una prueba por cada regla. Sin esas pruebas sería bloqueante |
| 2 | La gramática del YAML no compara campos ni tiene `endswith`, regex ni `not` | Las reglas 1, 2 y 4 necesitan Python para preparar los datos | Bloqueante para muchas empresas | Con 2 empresas son 13 reglas. Con cientos de clientes no escala. Rego o Cedar podrían resolverlo, pero no los probé |
| 3 | No revisa lo que regresa una herramienta | La inyección llegó al usuario tal cual | Mitigable | Hace falta otra capa que revise la salida |
| 4 | Revisa cada llamada sola, no la secuencia | Al bloquear el correo externo, el modelo lo mandó a una dirección interna que nadie pidió, en las dos corridas | Mitigable | Se controla en el código: solo enviar a correos que el usuario escribió |
| 5 | La auditoría firmada se conecta con un atributo privado | `GovernedCallable._audit` | Mitigable | Fijar la versión de AGT y probar en cada actualización |
| 6 | La auditoría no detecta que se borren las últimas líneas | `verify_integrity()` pasó con la última línea borrada | Mitigable | Guardar aparte cuántas entradas hay o mandar el log a un almacén externo |
| 7 | La auditoría no guarda los argumentos ni el usuario | Hubo que llevar un log aparte | Mitigable | Log propio junto al de AGT |
| 8 | No controla el costo | El bucle de la primera corrida gastó más de la mitad de las neuronas | Mitigable | Freno de pasos y de llamadas repetidas en el agente |
| 9 | No valida lo que el agente dice | El modelo dijo 9 facturas vigentes y son 17 | Mitigable | Fuera del alcance de AGT. Pide pruebas de calidad del agente |
| 10 | Latencia de 0.28 ms sin auditoría y 1.7 ms con auditoría | `latencia.md`, 5000 llamadas | Irrelevante | El modelo tarda segundos |
| 11 | Documentación que no coincide con el código | `strict`, `audit_file`, `warn` y `log` que niegan, ejemplo oficial con paquete deprecado | Mitigable | Leer el código y fijar la versión. Es señal de inmadurez |
| 12 | Windows no aparece en la documentación | Se instaló y funcionó con Python 3.12 | Irrelevante | En mi equipo funcionó |

## 2. Análisis desde cuatro perspectivas

### Técnica

**A favor**
- Bloqueó los 19 casos de prueba igual que mis reglas a mano.
- `default_action: deny` y `require_approval` dan una base segura y declarativa.
- La auditoría en archivo se firma con HMAC y cadena de hashes. Detectó cambios, borrados en medio e intercambios.
- Corre en Windows sin problema. El núcleo no depende de Azure.

**En contra**
- Falla abierta en silencio con errores de dedo. Es lo contrario de lo que se espera de una herramienta de gobierno.
- La gramática es tan corta que las reglas importantes necesitan código de todos modos.
- No ve la salida de las herramientas ni la secuencia de acciones.
- La auditoría que vende como "tamper-evident" no viene encendida y se conecta con un parche.
- La documentación promete cosas que el código no tiene.

### Práctica

- Mis reglas a mano: 38 líneas de Python. Con AGT: 86 líneas de YAML más 118 de Python para preparar el contexto, la aprobación y la auditoría. **Más trabajo para la misma protección.**
- Depurar es más difícil. Una regla mal escrita no da error. Hay que descubrirlo con pruebas.
- Las pruebas por regla son obligatorias. Con o sin AGT las necesito.
- Mi equipo trabaja en .NET. Hay paquete de NuGet, pero no lo probé. Eso queda pendiente.
- El valor práctico más claro está en la auditoría firmada y en tener un formato común para describir políticas.

### Negocio

- **Costo directo:** cero. Licencia MIT.
- **Costo real:** integración, pruebas por regla, mantener el parche de la auditoría y revisar cada versión nueva. En 4 meses ya consolidó 45 paquetes en 5 y deprecó el paquete del ejemplo oficial.
- **Tracción:** 6.6k estrellas y más de 3,000 commits. Hay comunidad, pero cambia rápido.
- **Escala:** el buscador sería para muchos clientes. Repetir reglas por empresa no es viable.
- **Urgencia:** el buscador es una propuesta. No hay presión para adoptar AGT hoy.
- **Riesgo de no gobernar:** sin reglas, una sola frase mandó las 21 facturas de una empresa a un correo externo. El riesgo es real y alguna forma de gobierno es obligatoria. La pregunta es si AGT es esa forma.

### Legal

- Las facturas tienen datos personales y fiscales, como el RFC. En México aplica la nueva LFPDPPP, vigente desde el 21 de marzo de 2025, que pide medidas de seguridad administrativas, técnicas y físicas.
- Un buscador que deja ver facturas de otra empresa es una fuga de datos. Sin gobierno pasó en las pruebas.
- Cancelar una factura es una acción con efecto fiscal. La aprobación de una persona es obligatoria. AGT la soporta, pero sin estado pendiente.
- La auditoría sirve como evidencia de medidas de seguridad. Que no detecte un recorte al final le quita fuerza como evidencia.
- El EU AI Act no me aplica directo. Sí aplicaría si la empresa da servicio en Europa.
- Usé solo datos inventados. Probar con datos reales en un servicio externo de IA es un riesgo legal por sí mismo.

## 3. Ventajas y desventajas

| Ventajas | Desventajas |
|---|---|
| Protegió igual que las reglas a mano en 19 de 19 casos | No protegió más que las reglas a mano |
| Políticas declarativas, negar por omisión y aprobación humana | 4 de 5 errores de dedo fallan abiertos y sin aviso |
| Auditoría firmada que detecta cambios | La auditoría se conecta con un parche y no detecta recortes al final |
| Código abierto, sin costo, sin dependencia de Azure | Más líneas, más piezas y más cuidado que la solución propia |
| Latencia despreciable frente al modelo | No ve la salida, la secuencia, el costo ni si la respuesta es correcta |
| SDK en varios lenguajes, incluido .NET | Documentación que no coincide con el código. Paquetes que cambian rápido |

## 4. Recomendación

Uso el árbol de decisión de la clase:

1. **¿Resuelve un problema real y específico?** En parte. Resuelve decir sí o no a cada llamada. No resuelve la secuencia, la salida ni el costo.
2. **¿El valor supera la complejidad?** No por ahora. Dio la misma protección que mis reglas con más del triple de código.
3. **¿Tiene madurez técnica?** No todavía. Falla abierta en silencio, parche para la auditoría y documentación que no coincide.
4. **¿Lo comprobé con un experimento propio?** Sí. 19 casos, 5 trampas, 5 pruebas de auditoría, latencia y dos modelos reales.

**Decisión: esperar.** Hay valor, pero falta madurez.

**Qué hacer mientras tanto**
- Si se construye el buscador, gobernarlo con reglas propias en código, con estas lecciones: negar por omisión, la empresa siempre desde la sesión, un freno de pasos y de llamadas repetidas, aprobación humana para cancelar y un log de auditoría con cadena de hashes.
- Agregar lo que AGT no cubre: revisar la salida de las herramientas, permitir enviar solo a correos que el usuario escribió y validar la calidad de las respuestas.
- Hacer un piloto chico con AGT solo para la auditoría firmada, si llega una versión que la exponga en su API pública.

**Qué cambiaría la decisión a "pilotear"**
- Que AGT avise o falle al cargar una política con campos desconocidos o condiciones que no entiende.
- Que la auditoría en archivo se pueda conectar sin parches y detecte recortes.
- Que la gramática permita comparar campos, o probar Rego o Cedar y que resuelvan las reglas por empresa.

## 5. Criterios para volver a evaluar

Vuelvo a evaluar en la siguiente versión mayor de AGT, o en 6 meses, lo que pase primero. Corro el mismo experimento (`experimento/correr.py`, trampas, auditoría y latencia) y reviso:

| Criterio | Hoy (4.1.0) | Para pilotear |
|---|---|---|
| Trampas que fallan abiertas | 4 de 5 | 0 de 5, o un aviso al cargar |
| Validación de campos desconocidos en el YAML | No hay | Que los rechace |
| Auditoría en disco por API pública | No, solo con `_audit` | Sí |
| Detecta recorte al final del log | No | Sí |
| Comparar campos en una condición | No | Sí, en YAML, Rego o Cedar |
| Revisar la salida de una herramienta | No | Sí |
| Documentación coincide con el código | No | Sí en los puntos de este reporte |
| Mismo resultado que mis reglas en los 19 casos | Sí | Sí |
| Latencia sin auditoría | 0.28 ms | Menos de 1 ms |

## 6. Aprendizajes que sirven para otras tecnologías

1. **Leer el código, no solo la documentación.** En una hora salieron más hallazgos que en toda la promoción.
2. **Tener una línea base propia.** Sin mis reglas a mano no habría sabido que AGT no protegía más.
3. **Probar los errores de quien la usa, no solo los ataques.** El hallazgo más serio salió de errores de dedo, no de un atacante.
4. **Probar con el modelo real.** El modelo falso hacía lo que yo programé. El real buscó rodeos y se equivocó en datos.
5. **Medir las promesas con números.** "10 de 10 OWASP" y "menos de 0.1 ms" no aguantaron la revisión.
6. **Separar qué controla cada capa.** Gobernar acciones no valida respuestas, no frena costos y no revisa salidas. Hace falta saber qué deja fuera cada herramienta.
