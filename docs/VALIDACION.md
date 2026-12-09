# Validación del empaquetado

Verificado localmente el 9 de diciembre de 2026:

- 49 pruebas de Python y dos pruebas Node aprobadas, sin omisiones. Cubren contratos, selección exclusiva, errores, portabilidad, perfiles Docker, lectores de secretos y disponibilidad de Qdrant.
- Las tres imágenes Docker se construyeron con los lockfiles suministrados. Cada perfil incluye sólo las dependencias de su motor.
- Consultas reales desde el portal a ambos motores con el ejemplo ficticio público: vectorial `answered`, grafo `found`, ambos HTTP 200 con una evidencia.
- Interfaz comprobada en escritorio y anchos móviles de 354 y 391 px: tres logos, selección, contexto, petición y JSON nativo. La evidencia del grafo muestra ambos campos documentales sin redactarlos.
- Una caída aislada de la API de grafos produjo HTTP 502 atribuido a grafos, sin fallback, sin mostrar resultados anteriores y conservando el formulario.
- Archivos publicables revisados por allowlist. Fuentes privadas, credenciales y resultados de consultas quedan fuera del repositorio y del contexto Docker.

Las pruebas de proveedor y navegador se realizaron de forma local y no se ejecutan automáticamente en GitHub. Los reportes con fuentes privadas no se distribuyen. Esta verificación comprueba el empaquetado y la conexión; no constituye un benchmark comparativo, prueba de carga, SLA, evaluación veterinaria ni integración con voz o WhatsApp.

Para repetir las comprobaciones automáticas sin inferencias:

```sh
uv sync --frozen
.venv/bin/python -m pytest -q
node --test tests/test_web_render.cjs
node --check web/app.js
.venv/bin/python -m compileall -q portal apps scripts
docker compose --profile vectorial --profile grafos config --quiet
```

Las pruebas de Compose requieren Docker CLI con Compose. Las consultas reales requieren bases importadas, APIs activas y una clave propia de OpenAI; pueden tener costo. El arranque y la pregunta ficticia están en el README.
