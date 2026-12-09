# Procedencia del código y los activos

Este monorepositorio reúne copias portables de dos laboratorios de conocimiento de Anita. Se copiaron por lista permitida únicamente módulos Python, el prompt operativo del planificador gráfico, manifiestos de dependencias/locks y el wrapper de arranque Neo4j. No se copiaron carpetas de corpus, paquetes, exportaciones, reportes, ejemplos históricos, secretos ni entornos virtuales.

| Destino | Procedencia y adaptación |
|---|---|
| `apps/vectorial/anita/` | Laboratorio de conocimiento vectorial. Conserva recuperación, modelos, planificación, generación, revisión, contratos y publicación. Configuración explícita propia, perfil ficticio por defecto, puertos nuevos y guardas HTTP locales. |
| `apps/grafos/app/` | API natural de evidencia. Conserva self-query, modelo, esquema, catálogo de lectura, fidelidad, límites y contratos. Identidad/hash/inventario derivados de un dataset validado configurable y hostname privado de Compose. |
| `apps/grafos/anita_graph/` | Modelo/importador declarativo transaccional. Default nuevo ficticio y configuración explícita de conexión. |
| `portal/`, `web/`, `scripts/`, `tests/` | Implementación nueva del portal común, arranque y pruebas. |
| `apps/*/fixtures/demo/` | Ejemplos nuevos de demostración ficticia: etiqueta violeta y recipiente de práctica. No son recomendaciones técnicas. |

No se atribuye a un commit inexistente la procedencia de los laboratorios originales. Las validaciones y métricas históricas del corpus de BIOS pertenecen a aquel corpus y build; no se presentan como aceptación de estos ejemplos nuevos. Los prompts conservan políticas y reglas de aplicación, sin transportar fuentes completas ni los datos personales de la encuesta.

Los logos BIOS y Qypher son los originales proporcionados para este trabajo. Agenx utiliza su SVG original negro del sistema de marca. `assets.json` contiene sus hashes de integridad. Los logos identifican a las organizaciones y no conceden derechos sobre sus marcas. No se distribuyen Chillax, Satoshi ni otros binarios tipográficos restringidos: la interfaz usa fuentes de sistema. Si el operador cuenta con licencia, puede añadir sus propias fuentes en una configuración local excluida de Git.

Las dependencias de los aplicativos se conservan en locks propios. Las imágenes de bases y la imagen Python usada para construir se fijan por digest; no se actualizaron los servicios anteriores para preparar estas copias. La infraestructura del laboratorio es autoalojada; las inferencias y embeddings usan OpenAI y requieren conectividad y una clave propia.
