N = 5000 llamadas por celda, tras 50 de calentamiento. Microsegundos.

| configuración | camino | media | p50 | p95 | p99 |
|---|---|---|---|---|---|
| sin reglas | permitido |      4.6 |      3.1 |      8.9 |     12.8 |
| manual | permitido |      6.7 |      5.0 |     14.5 |     21.2 |
| manual | bloqueado |      5.1 |      4.4 |     12.4 |     14.3 |
| agt sin auditoría | permitido |    280.8 |    245.4 |    464.9 |    676.6 |
| agt sin auditoría | bloqueado |    280.7 |    253.7 |    432.6 |    691.9 |
| agt con auditoría a archivo | permitido |   1703.8 |   1506.5 |   2479.4 |   2983.4 |
| agt con auditoría a archivo | bloqueado |   1771.3 |   1607.6 |   2535.3 |   3390.6 |
