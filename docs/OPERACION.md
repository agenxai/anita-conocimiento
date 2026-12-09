# Operación y verificación

## Estados y errores

`GET /health` del portal sólo acredita su proceso. `GET /api/services` comprueba `/ready` de ambos motores de manera independiente y conserva la respuesta de readiness de cada uno. Se ejecuta al abrir la página o pulsar «Actualizar estado»; no lanza una consulta generativa ni un bootstrap.

| Caso | Comportamiento del portal |
|---|---|
| Entrada inválida | HTTP 422; no se despacha al motor |
| Contexto vectorial >1500 caracteres | HTTP 422 explícito; no se trunca |
| Otro tipo de contenido / cuerpo >40 KB | HTTP 415 / 413 |
| Dependencia sin conexión | HTTP 502, `backend_unavailable` y motor solicitado |
| Tiempo agotado | HTTP 504, `backend_timeout` y motor solicitado |
| Respuesta excesiva del backend | HTTP 502, `backend_response_too_large` |
| Error HTTP nativo | Mismo código y bytes del backend; sin fallback |
| Selección durante una consulta | Formulario conservado, resultado anterior retirado; se ignoran respuestas tardías |

La petición vectorial lleva un perfil fijado por configuración del servidor, `channel:text` y `operation:auto`. El contexto libre se envía como **un turno de usuario**, no como respuesta previa de Anita ni como datos tipados inferidos. El JSON de ambas APIs permanece intacto en la salida del proxy. Los errores del proxy llevan `X-Anita-Contract: portal-error`; una respuesta del backend lleva `native`. La interfaz explica la diferencia entre respuesta redactada y evidencia.

Los clientes no pueden aportar destinos, Cypher, credenciales ni flags de administración. Las solicitudes usan `httpx` sin proxies del entorno, sin reintentos y sin seguimiento de redirects. Host/Origin y límites de cuerpo se comprueban; el navegador llama al mismo origen. Las claves permanecen en los backends. No se registran preguntas ni cuerpos mediante access logs en los comandos de arranque suministrados.

## Diagnóstico local

Desde el mismo equipo:

```sh
curl --fail http://127.0.0.1:18100/health
curl http://127.0.0.1:18100/api/services
curl http://127.0.0.1:18101/ready
curl http://127.0.0.1:18102/ready
```

Una API no lista nunca habilita el otro motor como alternativa automática. Comprueba la clave del aplicativo, los puertos propios, el perfil/dataset configurado y la importación explícita. No publiques `.env`, resultados de consultas ni logs privados para diagnosticar. Los servicios previos no deben reiniciarse por un problema de este proyecto.

El total del grafo está limitado a 20 segundos, con proveedor a 15 y operación Neo4j a 3. El proxy espera hasta 25 segundos al grafo y 120 al vectorial; se puede reducir cada valor mediante `GRAFOS_TIMEOUT` / `VECTORIAL_TIMEOUT` (1–180 segundos). Un timeout del proxy no garantiza cancelar una operación ya aceptada por el backend.

## Pruebas reproducibles

```sh
uv sync --frozen
.venv/bin/python -m pytest -q
node --check web/app.js
.venv/bin/python -m compileall -q portal apps scripts
docker compose --profile vectorial --profile grafos config --quiet
docker compose build portal vectorial grafos
```

Las pruebas nuevas usan transportes HTTP controlados y fixtures públicas: selección exclusiva, adaptación/previsualización, preservación de bytes y código nativos, errores/timeout, readiness independiente, límites de entrada, rechazo de destinos arbitrarios/redirects y portabilidad de ambos paquetes. No reemplazan la prueba real de proveedor y almacenes, ni constituyen una evaluación veterinaria. Los servicios de smoke se deben cerrar al terminar; las bases de entrega se administran por separado y se conservan sin borrar volúmenes.

El importador gráfico conserva su validación declarativa y transacción por namespace. No tiene bloqueo entre importadores del mismo namespace: no se deben ejecutar concurrentemente. El API de grafos no publica fuentes. El importador vectorial conserva la activación transaccional y el histórico; ninguna importación se ejecuta automáticamente desde el navegador.
