const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

function harness() {
  const nodes = new Map();
  const node = () => ({textContent: '', children: [], dataset: {}, append(child) { this.children.push(child); }, replaceChildren(...children) { this.children = children; }, addEventListener() {}});
  const document = {createElement: node, querySelectorAll: () => [], getElementById(id) { if (!nodes.has(id)) nodes.set(id, node()); return nodes.get(id); }};
  const context = vm.createContext({document, fetch: async () => ({ok: true, json: async () => ({vectorial: {available: false}, grafos: {available: false}})})});
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8'), context);
  return {document, context};
}

function evidence(shortAnswer, text) {
  return {id: 'fictional-test', data: {question: 'Pregunta ficticia', short_answer: shortAnswer}, text, conditions: {documentary_only: true}, graph: {nodes: []}, citation: {file: 'fictional.txt', line: 2, sha256: 'fictional-hash'}};
}

test('graph card exposes both literal documentary texts and keeps conditions, citation and native JSON untouched', () => {
  const {document, context} = harness();
  const data = {status: 'found', evidence: [evidence('Respuesta corta ficticia.', 'Detalle documental ficticio.')]};
  const original = JSON.stringify(data);
  document.getElementById('response-json').textContent = original;
  context.render(data, 'grafos');
  const card = document.getElementById('evidence').children[1];
  assert.deepEqual(card.children.map(child => child.textContent), ['Pregunta ficticia', 'Respuesta corta ficticia.', 'Detalle documental ficticio.', 'fictional.txt · línea 2 · SHA-256 fictional-hash', JSON.stringify({conditions: data.evidence[0].conditions, graph: data.evidence[0].graph}, null, 2)]);
  assert.equal(JSON.stringify(data), original);
  assert.equal(document.getElementById('response-json').textContent, original);
});

test('identical short and detailed text is displayed once; vectorial excerpt remains visible', () => {
  const {document, context} = harness();
  context.render({status: 'found', evidence: [evidence('Texto documental ficticio.', 'Texto documental ficticio.')]}, 'grafos');
  const card = document.getElementById('evidence').children[1];
  assert.equal(card.children.filter(child => child.textContent === 'Texto documental ficticio.').length, 1);
  context.render({status: 'answered', answer: 'Respuesta ficticia.', evidence: [{id: 'demo', excerpt: 'Extracto literal ficticio.'}]}, 'vectorial');
  assert.equal(document.getElementById('evidence').children[1].children[1].textContent, 'Extracto literal ficticio.');
});
