// Drive the same controls as a reader opening comparison.html, without a browser.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInNewContext} = require('node:vm');
const page = readFileSync('comparison.html', 'utf8');
const data = page.split('<script id="comparison-data" type="application/json">')[1].split('</script>')[0];
const nodes = new Map();
const root = {querySelector(id) {
  if (/^#(budget-)?chart-\d+$/.test(id)) return null;
  if (!nodes.has(id)) nodes.set(id, {addEventListener(event, fn) {this[event] = fn;}});
  return nodes.get(id);
}};
const window = {};
runInNewContext(page.split('<script>')[1].split('</script>')[0], {
  window, ResizeObserver: class {observe() {}},
  document: {getElementById: id => id === 'comparison-data' ? {textContent: data} : root},
});
const report = window.__comparison;
const control = id => nodes.get('#' + id);
function choose(id, value) {
  const select = control(id);
  select.value = value;
  select.change({target: select});
}
const rows = () => report.selection.rows;
const reference = () => control('reference').value;
const datadog = 'datadog-opus-2026-12-15';
const grafana = 'grafana-opus-2026-12-16';
const signoz = 'signoz-opus-2026-12-15';
const row = id => rows().find(r => r.id === id);
const note = report.data.interactive.datasets.find(d => d.id === datadog).comparison_note;
const showsNote = () => control('population-note').textContent.includes(note);
const original = reference();
assert.equal(report.state.model, 'haiku');
assert.ok(!showsNote());
choose('model', 'opus');
assert.ok(row(reference()));
assert.ok(!control('reference').innerHTML.includes('value="' + original + '"'));
assert.ok(showsNote());
for (const id of [grafana, signoz]) {
  const dataset = report.data.interactive.datasets.find(d => d.id === id);
  assert.ok(control('population-note').textContent.includes(dataset.comparison_note));
}
assert.equal(row(datadog).first_identified, 115);
assert.equal(row(datadog).first_accepted, 114);
choose('reference', grafana);
for (const population of ['native', 'shared']) {
  choose('population', population);
  const shared = population === 'shared';
  const dd = row(datadog);
  assert.equal(dd.passed, 174);
  assert.equal(dd.eligible, 192);
  assert.equal(dd.attempted, shared ? 192 : 195);
  assert.equal(dd.attempted_questions, shared ? 64 : 65);
  assert.ok(Math.abs(dd.correct - 174 / dd.attempted) < 1e-12);
  assert.equal(row(grafana).passed, shared ? 181 : 184);
  assert.equal(row(signoz).passed, shared ? 182 : 185);
  // Paired intervals use the intersection of the pair even in the shared view.
  assert.equal(row(signoz).difference.questions, 65);
  assert.equal(dd.difference.questions, 64);
  assert.equal(reference(), grafana);
}
choose('comparison-view', 'family:SigNoz');
assert.equal(rows().length, 1);
assert.equal(reference(), signoz);
assert.ok(control('reference').disabled);
assert.ok(control('population').disabled);
assert.equal(control('population').value, 'native');
assert.ok(!control('population-note').textContent.includes('Paired differences'));
assert.ok(!control('metrics').innerHTML.includes('Pass-rate difference'));
assert.ok(!control('charts').innerHTML.includes('Pass-rate difference'));
assert.ok(!showsNote());
choose('comparison-view', 'vendors');
assert.ok(!control('reference').disabled);
assert.ok(!control('population').disabled);
assert.equal(control('population').value, 'shared');
assert.ok(control('charts').innerHTML.includes('Pass-rate difference'));
choose('comparison-view', 'family:Coralogix');
assert.notEqual(report.state.model, 'opus');
assert.ok(row(reference()));
assert.ok(!showsNote());
choose('comparison-view', 'vendors');
choose('model', 'opus');
choose('model', 'sonnet');
assert.ok(row(reference()));
assert.ok(!showsNote());
