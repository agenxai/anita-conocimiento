const $ = id => document.getElementById(id);
const names = {vectorial: 'Vectorial', grafos: 'Grafos'};
let engine = 'vectorial', generation = 0, pending;
const pretty = value => JSON.stringify(value, null, 2);
const textNode = (tag, text, className) => { const node = document.createElement(tag); node.textContent = text; if (className) node.className = className; return node; };
function clearResult(message) {
  $('result-content').hidden = true;
  $('request-state').textContent = message;
  $('request-json').textContent = 'Sin petición.';
  $('response-json').textContent = 'Sin respuesta.';
  $('http-status').textContent = 'Sin respuesta.';
  $('adaptation').textContent = 'Verás el JSON real después de consultar.';
  $('request-details').open = false;
  $('response-details').open = false;
}
function selected() {
  engine = document.querySelector('input[name="engine"]:checked').value;
  ++generation;
  pending?.abort();
  $('submit').disabled = false;
  $('submit').textContent = `Consultar ${engine} ↗`;
  $('result-engine').textContent = names[engine];
  $('context-note').textContent = engine === 'grafos'
    ? 'Resume lo ya conversado para aclarar referencias en tu pregunta. Grafos admite hasta 6000 caracteres.'
    : 'Resume lo ya conversado para aclarar referencias en tu pregunta. Vectorial admite hasta 1500 caracteres.';
  clearResult(`Motor ${names[engine]} seleccionado. El formulario se conserva; realiza una nueva consulta.`);
}
document.querySelectorAll('input[name="engine"]').forEach(input => input.addEventListener('change', selected));
async function refreshServices() {
  const button = $('refresh-services'); button.disabled = true;
  for (const name of Object.keys(names)) { const node = $(`service-${name}`); node.textContent = 'Verificando…'; delete node.dataset.ready; }
  try {
    const response = await fetch('/api/services', {cache: 'no-store'});
    if (!response.ok) throw Error('services');
    const data = await response.json();
    for (const name of Object.keys(names)) {
      const status = data[name], node = $(`service-${name}`);
      node.dataset.ready = String(status.available);
      node.textContent = status.available ? `Listo · HTTP ${status.http_status}` : `No disponible${status.http_status ? ` · HTTP ${status.http_status}` : ''}`;
    }
  } catch { for (const name of Object.keys(names)) { $(`service-${name}`).textContent = 'Estado no disponible'; $(`service-${name}`).dataset.ready = 'false'; } }
  finally { button.disabled = false; }
}
$('refresh-services').addEventListener('click', refreshServices);
function render(data, requestedEngine) {
  $('result-content').hidden = false;
  $('native-status').textContent = `Estado nativo: ${data.status ?? 'sin estado de dominio'}`;
  $('answer-title').textContent = requestedEngine === 'grafos' ? 'Evidencia recuperada' : 'Respuesta';
  $('answer').textContent = requestedEngine === 'grafos'
    ? (data.clarification || 'Este motor no redacta una respuesta final. Revisa las fuentes y sus condiciones.')
    : (data.answer || data.detail || 'El motor no entregó una respuesta redactada.');
  $('warnings').replaceChildren();
  for (const warning of data.warnings || []) $('warnings').append(textNode('p', warning, 'warning'));
  const evidence = $('evidence'); evidence.replaceChildren();
  if (Array.isArray(data.evidence) && data.evidence.length) evidence.append(textNode('h3', `Fuentes · ${data.evidence.length}`));
  for (const item of data.evidence || []) {
    const card = textNode('article', '', 'evidence-card');
    card.append(textNode('strong', item.title || item.data?.question || item.id));
    const documentaryTexts = [...new Set([item.data?.short_answer, item.text || item.excerpt].filter(text => typeof text === 'string' && text.length))];
    for (const text of documentaryTexts) card.append(textNode('p', text));
    const citation = item.citation || item;
    card.append(textNode('p', `${citation.file || ''}${citation.line ? ` · línea ${citation.line}` : ''}${citation.sha256 ? ` · SHA-256 ${citation.sha256}` : ''}`, 'citation'));
    if (item.conditions) card.append(textNode('pre', pretty({conditions: item.conditions, graph: item.graph})));
    evidence.append(card);
  }
  if (!data.evidence?.length) evidence.append(textNode('p', 'Sin evidencia en esta respuesta.', 'help'));
  $('metrics-json').textContent = pretty({timings: data.timings ?? null, usage: data.usage ?? null, model_calls: data.model_calls ?? null, knowledge_version: data.knowledge_version ?? data.dataset ?? null, metadata: data.metadata ?? null});
}
$('question-form').addEventListener('submit', async event => {
  event.preventDefault();
  const requestedEngine = engine, run = ++generation;
  pending?.abort(); pending = new AbortController();
  const signal = pending.signal;
  const body = {question: $('question').value, context: $('context').value};
  clearResult(`Consultando ${names[requestedEngine]}…`);
  $('submit').disabled = true;
  try {
    const previewResponse = await fetch(`/api/${requestedEngine}/request`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: pretty(body), signal});
    const preview = await previewResponse.json();
    if (run !== generation) return;
    if (!previewResponse.ok) { $('response-json').textContent = pretty(preview); $('response-details').open = true; $('http-status').textContent = `Portal · HTTP ${previewResponse.status}`; $('request-state').textContent = 'Revisa la entrada. No se envió una consulta al motor.'; return; }
    $('request-json').textContent = pretty(preview.body);
    $('adaptation').textContent = `${names[requestedEngine]} · ${preview.method} ${preview.path}. ${requestedEngine === 'vectorial' ? 'Contexto libre → history; context tipado vacío. Perfil fijado por el operador.' : 'Pregunta y contexto originales.'}`;
    const response = await fetch(`/api/${requestedEngine}/query`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: pretty(body), signal});
    const raw = await response.text();
    if (run !== generation) return;
    let data; try { data = JSON.parse(raw); } catch { data = null; }
    $('response-json').textContent = data === null ? raw : pretty(data);
    $('http-status').textContent = `${names[requestedEngine]} · HTTP ${response.status} · ${response.headers.get('X-Anita-Contract') === 'native' ? 'contrato nativo' : 'error de entrada/portal'}`;
    $('request-state').textContent = response.ok ? `Consulta terminada · ${names[requestedEngine]}.` : `La consulta a ${names[requestedEngine]} devolvió HTTP ${response.status}. Revisa el detalle.`;
    if (data && response.ok) render(data, requestedEngine);
    else { $('response-details').open = true; }
  } catch (error) {
    if (run !== generation || error.name === 'AbortError') return;
    $('request-state').textContent = `No se pudo completar la consulta a ${names[requestedEngine]}. No se recibió un resultado.`;
  } finally { if (run === generation) { $('submit').disabled = false; pending = null; } }
});
refreshServices();
