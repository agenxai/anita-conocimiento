# Fuentes privadas sólo locales

El checkout público arranca con fixtures ficticias nuevas. Un despliegue puede consultar fuentes locales autorizadas sin publicarlas. La persona responsable debe revisar su aprobación y aplicabilidad; el portal no publica ni modifica fuentes desde el navegador.

Guarda los paquetes en `local-data/`, ignorado por Git y por Docker. No copies secretos ni env de otro proyecto. Los ejemplos siguientes describen rutas genéricas; no incluyen corpus real.

## Paquete vectorial

Prepara `local-data/vectorial/manifest.json` y sus fuentes JSONL, CSV o Markdown, conforme al cargador `apps/vectorial/anita/packages.py`. Cada unidad requiere `id`, `title` y `text`; indica aprobación, especie, etapa y vigencia cuando correspondan. Las referencias de archivos se confinan al paquete y se validan antes de publicar. El CLI conserva diff, publicación, versiones y rollback.

Con una clave propia en el entorno y las bases propias activas:

```sh
.venv/bin/python scripts/bootstrap.py vectorial --package local-data/vectorial
```

El perfil consultado debe coincidir con el `profile` del manifiesto. Por ejemplo, para un perfil local `real`, arranca la API y el portal así, en terminales separadas:

```sh
KNOWLEDGE_PROFILE=real .venv/bin/python scripts/run.py vectorial
VECTORIAL_PROFILE=real .venv/bin/python scripts/run.py portal
```

`KNOWLEDGE_PROFILE` cambia el default del API y su readiness. `VECTORIAL_PROFILE` fija el perfil que el proxy incluye en la petición. No se permite al texto de una consulta cambiarlo. Puedes registrar ambos valores en el `.env` propio 0600 que carga `scripts/run.py`, sin versionarlo.

Para validar o inspeccionar diferencias sin publicar, utiliza `python -m anita.cli validate /ruta/absoluta/al/paquete` o `diff` desde `apps/vectorial`, con las variables `KNOWLEDGE_DSN` y `QDRANT_URL` del entorno propio. Publicar genera embeddings de las fuentes autorizadas en OpenAI. Un paquete privado, sus originales base64 y los datos de las bases nunca se agregan a Git.

## Dataset gráfico

Prepara `local-data/grafos/dataset.json` y sus archivos fuente referenciados. El esquema exige hashes/bytes, filas reversibles, estados de aprobación y asociaciones numéricas documentales. No uses un export con originales base64 como fuente del repositorio público.

```sh
.venv/bin/python scripts/bootstrap.py grafos --dataset local-data/grafos/dataset.json
```

Arranca el API con la ruta **absoluta** al mismo dataset validado:

```sh
GRAPH_DATASET_FILE=/ruta/absoluta/al/repositorio/local-data/grafos/dataset.json .venv/bin/python scripts/run.py grafos
```

El namespace, hash e inventario esperados se calculan de esa fuente. Si la base y el archivo no coinciden, el API falla explícitamente sin consultar otro dataset. No se deben importar concurrentemente dos paquetes del mismo namespace. Conserva una copia privada del paquete anterior para restaurarlo explícitamente. Una ampliación del corpus requiere reevaluar calidad y aplicabilidad; el inventario nuevo no acredita calidad por sí solo.

## Docker y publicación

Los Dockerfiles copian código y fixtures ficticias por rutas explícitas. `.dockerignore` excluye `local-data/`, `.env*` y `.secrets/`. Un contenedor que necesite corpus privado debe recibir un montaje **de sólo lectura** configurado por el operador fuera de Git, además de las variables de perfil/dataset correspondientes. No edites los Dockerfiles para incorporar esas fuentes.

Antes de publicar, inspecciona la lista exacta de archivos y objetos Git. La publicación sólo puede incluir código, documentación genérica, logos autorizados y fixtures ficticias de `apps/*/fixtures/demo/`. También quedan fuera reportes de consultas reales, descargas de fuentes, Excel, credenciales, binarios tipográficos y volúmenes. Un archivo ignorado no se vuelve seguro por estar dentro de `fixtures/`: no cambies los ejemplos públicos por fuentes privadas.
