from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def isolated(app, script):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('OPENAI_', 'GRAPH_', 'KNOWLEDGE_', 'QDRANT_', 'PYTHONPATH'))}
    return subprocess.run([sys.executable, '-c', script], cwd=ROOT / 'apps' / app, env=env, capture_output=True, text=True, check=True).stdout


def test_vectorial_package_and_contract_are_portable_without_network():
    result = json.loads(isolated('vectorial', '''import json
from anita.packages import load_package
from anita.models import Query
from anita import config
p=load_package('fixtures/demo')
try: config.api_key()
except RuntimeError: missing=True
print(json.dumps({'profile':p['profile'],'units':len(p['units']),'default':Query(question='Demo').profile,'missing_key':missing,'unit':p['units'][0]['id']}))'''))
    assert result == {'profile': 'synthetic', 'units': 1, 'default': 'synthetic', 'missing_key': True, 'unit': 'demo-etiqueta'}


def test_graph_identity_and_inventory_derive_from_validated_fictitious_dataset():
    data = json.loads(isolated('grafos', '''import json
from app.config import NAMESPACE,DATASET_HASH,INVENTORY,Settings
from anita_graph.model import load_dataset,project,DEFAULT_DATASET
p=project(load_dataset(),DEFAULT_DATASET.parent)
print(json.dumps({'namespace':NAMESPACE,'hash':DATASET_HASH,'inventory':INVENTORY,'matches':DATASET_HASH==p['dataset_sha256'],'url':Settings().graph_url}))'''))
    assert data['namespace'] == 'anita-demo'
    assert data['matches'] is True
    assert data['inventory'] == {'nodes': 6, 'relationships': 6}
    assert ':17480/' in data['url']


def test_graph_tampered_source_is_rejected(tmp_path):
    fixture = ROOT / 'apps/grafos/fixtures/demo'
    shutil.copytree(fixture, tmp_path / 'demo')
    (tmp_path / 'demo/faq-demo.txt').write_text('Un contenido alterado')
    script = f"from anita_graph.model import load_dataset; load_dataset({str(tmp_path / 'demo/dataset.json')!r})"
    env = dict(os.environ, PYTHONPATH=str(ROOT / 'apps/grafos'))
    process = subprocess.run([sys.executable, '-c', script], env=env, capture_output=True, text=True)
    assert process.returncode != 0 and 'Hash/bytes incorrectos' in process.stderr


def test_missing_key_script_fails_before_starting_a_server():
    env = {k:v for k,v in os.environ.items() if k != 'OPENAI_API_KEY'}
    for app in ['vectorial', 'grafos']:
        result = subprocess.run([sys.executable, 'scripts/run.py', app], cwd=ROOT, env=env, capture_output=True, text=True, timeout=5)
        assert result.returncode == 1
        assert 'OPENAI_API_KEY requerida' in result.stderr


def test_demo_sources_are_new_and_contain_no_archived_exports():
    for app in ['vectorial', 'grafos']:
        fixtures = ROOT / 'apps' / app / 'fixtures'
        assert len(list(fixtures.rglob('*.*'))) == 2
        for file in fixtures.rglob('*.*'):
            assert 'original_base64' not in file.read_text()
            assert 'fictici' in file.read_text().casefold() or file.name in ['manifest.json', 'dataset.json']


def test_original_authorized_logos_are_identical():
    # Hashes of the three authorized assets, checked without external paths.
    expected = json.loads((ROOT / 'docs/assets.json').read_text())
    for name, sha in expected.items():
        assert hashlib.sha256((ROOT / 'web/assets' / name).read_bytes()).hexdigest() == sha


def test_alternative_private_graph_dataset_is_explicit_and_changes_expected_identity(tmp_path):
    fixture = ROOT / 'apps/grafos/fixtures/demo'
    shutil.copytree(fixture, tmp_path / 'own')
    file = tmp_path / 'own/dataset.json'
    dataset = json.loads(file.read_text())
    dataset.update(namespace='anita-own-test', revision='own-test-2')
    file.write_text(json.dumps(dataset))
    env = {k:v for k,v in os.environ.items() if not k.startswith(('OPENAI_', 'GRAPH_', 'PYTHONPATH'))}
    env.update(GRAPH_DATASET_FILE=str(file), PYTHONPATH=str(ROOT / 'apps/grafos'))
    result = subprocess.run([sys.executable, '-c', 'import json; from app.config import NAMESPACE,DATASET_HASH,INVENTORY; print(json.dumps([NAMESPACE,DATASET_HASH,INVENTORY]))'], env=env, check=True, text=True, capture_output=True)
    name, sha, inventory = json.loads(result.stdout)
    public = json.loads(isolated('grafos', 'import json; from app.config import DATASET_HASH; print(json.dumps(DATASET_HASH))'))
    assert name == 'anita-own-test' and sha != public
    assert inventory == {'nodes':6, 'relationships':6}
