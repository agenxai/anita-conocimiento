# Anita · conocimiento

Portal local para comparar dos aplicativos independientes: uno recupera fuentes y redacta una respuesta; otro recupera evidencia documental de un grafo. Cada consulta usa exclusivamente el motor seleccionado. El portal conserva su JSON y código HTTP, y permite inspeccionar la petición real.

El repositorio público incluye **sólo código, tres logos autorizados y ejemplos ficticios nuevos**. La fixture trata una etiqueta violeta de un galpón de demostración; no ofrece instrucciones de manejo animal. Las fuentes de BIOS se cargan sólo de manera local y quedan fuera de Git y del contexto de construcción Docker.

## Arranque con Python en el equipo y bases en Docker

Requisitos: Python ≥3.12, [uv](https://docs.astral.sh/uv/), Docker con Compose. Ejecuta desde la raíz del repositorio:

```sh
uv sync --frozen
python3 scripts/init_local.py
docker compose --profile vectorial-db --profile grafos-db up -d --wait
```

`init_local.py` genera `.env` y `.secrets/neo4j_auth` propios, privados, modo 0600. No busca ni reutiliza credenciales de otros proyectos; una segunda ejecución conserva los archivos existentes. Configura `OPENAI_API_KEY` en el entorno de tu terminal mediante tu mecanismo habitual. No hay una clave incluida.

Publica los ejemplos ficticios en los almacenes nuevos:

```sh
.venv/bin/python scripts/bootstrap.py grafos
.venv/bin/python scripts/bootstrap.py vectorial
```

El bootstrap vectorial envía el ejemplo ficticio a OpenAI para generar embeddings. El bootstrap gráfico valida/importa el dataset y crea un índice de texto; no usa OpenAI. En tres terminales que tengan la clave en el entorno:

```sh
.venv/bin/python scripts/run.py vectorial
.venv/bin/python scripts/run.py grafos
.venv/bin/python scripts/run.py portal
```

Abre **http://127.0.0.1:18100/**. Una pregunta común para ambos motores es: «¿Qué significa la etiqueta violeta en el galpón de demostración?». Cada comando inicia un único proceso, sin watcher; Ctrl+C lo termina. Portal puede arrancar sin clave. Los scripts de los dos aplicativos fallan con un mensaje explícito si falta `OPENAI_API_KEY`.

Para ejecutar sólo un aplicativo, inicia su perfil `vectorial-db` o `grafos-db`, su bootstrap y su API, además del portal. El otro motor aparecerá no disponible y no se utilizará como fallback.

| Componente propio | Puerto local |
|---|---:|
| Portal | 18100 |
| API vectorial | 18101 |
| API de grafos | 18102 |
| PostgreSQL vectorial | 55440 |
| Qdrant vectorial | 16340 |
| Neo4j HTTP / Bolt | 17480 / 17690 |

Todos los puertos publicados usan `127.0.0.1`. El proyecto Compose `anita-labs` y sus cuatro volúmenes son nuevos. No emplean los volúmenes ni los nombres de los laboratorios anteriores.

## Alternativa: aplicativos completos en Compose

Después de `scripts/init_local.py` y con `OPENAI_API_KEY` configurada:

```sh
docker compose --profile vectorial up -d --build
docker compose --profile grafos up -d --build
```

Cada perfil incluye el portal y sólo las dependencias de su motor. Se pueden combinar `--profile vectorial --profile grafos`. Los servicios `*-import` terminan tras cargar el ejemplo; las APIs dependen de su finalización correcta. Repetir la publicación vectorial del mismo paquete es idempotente. La importación gráfica reemplaza únicamente su namespace en una transacción.

Compose pasa la clave a los procesos de aplicación por entorno; Docker puede mostrar ese entorno a quien administra el daemon. El arranque Python anterior evita incorporar la clave al entorno registrado de los contenedores. Nunca pases claves como argumento de construcción ni versiones archivos privados.

## Sólo portal contra APIs existentes

No reinicies los aplicativos por utilizar el portal. Desde la raíz, configura explícitamente los destinos y el perfil vectorial que ya estén activos:

```sh
VECTORIAL_URL=http://127.0.0.1:18083 GRAFOS_URL=http://127.0.0.1:18085 VECTORIAL_PROFILE=real .venv/bin/python scripts/run.py portal
```

El portal no contiene claves de OpenAI ni credenciales de las bases. Su disponibilidad y la de los motores se comprueban por separado. Los destinos se fijan en el servidor; el navegador sólo admite motor, pregunta y contexto. No acepta URLs proporcionadas por clientes.

Para el perfil Docker `portal`, usa `VECTORIAL_URL=http://host.docker.internal:18083` y `GRAFOS_URL=http://host.docker.internal:18085` con `VECTORIAL_PROFILE=real`. En Linux, la aplicación existente debe aceptar la conexión desde el bridge Docker; para APIs estrictamente loopback usa el portal Python en el equipo. No se amplían las guardas de los servicios previos.

## Contratos y diferencias

| | Vectorial | Grafos |
|---|---|---|
| Salida | `answer`, evidencia, estado y versión | Evidencia, condiciones, citas, recorrido y estado; no respuesta final |
| Recuperación | Embeddings + búsqueda léxica + RRF | Plan tipado y catálogo Cypher parametrizado de lectura |
| Modelos conservados | `text-embedding-3-small`; planificación/generación/revisión `gpt-5.4`, esfuerzo bajo | Una self-query `gpt-5.4-mini-2026-03-17`, esfuerzo `none`, `store:false` |
| Contexto libre del portal | Un turno `user` en `history`, objeto `context` tipado vacío; máximo 1500 caracteres | Campo `context` de texto; máximo 6000 caracteres |
| Fuentes públicas por defecto | Perfil `synthetic` | Namespace `anita-demo` |
| Medición | Timings y metadatos nativos; sin inventar costo cuando no se informa | Timings, tokens, estimación de costo del recuperador y llamadas por etapa |

La pregunta admite hasta 3000 caracteres. Los campos y estados nativos no se convierten a un contrato de respuesta artificial. El detalle «Petición enviada al motor» muestra la adaptación completa. No se extraen campos tipados por heurísticas del portal. El servicio vectorial conserva su planificación de contexto.

El grafo no ejecuta Cypher del usuario ni del modelo. Conserva las guardas de aplicabilidad, aprobación y namespace. El hash y el inventario esperados se derivan del dataset validado configurado, y readiness exige que la base coincida. El catálogo se mantiene de sólo lectura; Neo4j Community utiliza una cuenta administrativa propia, **no RBAC**.

Las cifras de los motores miden trabajos distintos y no son un benchmark comparable. La estimación del grafo conserva una tarifa fechada del laboratorio (8 de diciembre de 2026), no representa una factura ni un precio garantizado. Consulta tu proveedor para facturación actual. No hay pruebas de carga, SLA, validación veterinaria ni integración con voz/WhatsApp.

## Operación y desarrollo

- [Fuentes privadas sólo locales](docs/FUENTES-LOCALES.md).
- [Errores, aislamiento y verificación](docs/OPERACION.md).
- [Origen del código y activos](docs/PROCEDENCIA.md).
- [Validación y límites de la entrega](docs/VALIDACION.md).

```sh
.venv/bin/python -m pytest -q
node --test tests/test_web_render.cjs
node --check web/app.js
docker compose --profile vectorial --profile grafos config --quiet
```

El portal cancela la visualización de una petición al cambiar de motor y descarta cualquier respuesta tardía. Cancelar la espera en el navegador no garantiza cancelar trabajo ya aceptado por un proveedor. Conserva el formulario y nunca atribuye un resultado anterior a otro motor.

Para detener sólo estos contenedores sin borrar datos:

```sh
docker compose --profile vectorial --profile grafos --profile vectorial-db --profile grafos-db down
```

No uses `down -v` si quieres conservar sus fuentes y versiones. Este laboratorio está destinado a formación y uso local; no configura un despliegue público del servicio.
