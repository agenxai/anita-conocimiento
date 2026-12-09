"""Importa sólo el dataset validado seleccionado y crea su índice de lectura."""
from app.config import DATASET_FILE, INDEX_NAME
from anita_graph.model import load_dataset, project
from anita_graph.db import import_graph, transaction, statement


def main():
    graph = project(load_dataset(DATASET_FILE), DATASET_FILE.parent)
    result = import_graph(graph)
    # Nombre constante del catálogo, nunca suministrado por el cliente.
    if INDEX_NAME != 'anita_api_faq_text_v1':
        raise ValueError('Índice no reconocido')
    transaction([statement("CREATE FULLTEXT INDEX anita_api_faq_text_v1 IF NOT EXISTS FOR (f:FAQ) ON EACH [f.question,f.topic,f.keywords,f.detailed_answer] OPTIONS {indexConfig: {`fulltext.analyzer`: 'spanish', `fulltext.eventually_consistent`: false}}")])
    transaction([statement('CALL db.awaitIndexes(60)')])
    import json
    print(json.dumps(result))


if __name__ == '__main__':
    main()
