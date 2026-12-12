function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function links(sources) {
  const foot = node("div", "card-foot");
  const list = node("span");
  sources.forEach(({label, url}, i) => {
    if (i) list.append(" · ");
    const link = node("a", "", label);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    list.append(link);
  });
  foot.append(list);
  return foot;
}

function cardHeading(name, period) {
  const head = node("div", "card-head");
  head.append(node("h3", "card-name", name));
  if (period) head.append(node("span", "card-freq", period));
  return head;
}

function metricCard(metric) {
  const card = node("article", "card");
  const criteria = node("div", "price-details");
  const fields = node("dl");
  for (const [label, value] of [["활용", metric.use], ["확보 경로", metric.access], ["집계 기준", metric.basis]]) {
    fields.append(node("dt", "", label), node("dd", "", value));
  }
  criteria.append(fields);
  card.append(cardHeading(metric.name, metric.period), criteria, links(metric.sources));
  return card;
}

function snapshotCard(metric) {
  const card = node("article", "card");
  const stat = node("div", "card-stat");
  stat.append(node("span", "stat-value", metric.value), node("span", "stat-date", metric.basis));
  card.append(cardHeading(metric.name), stat, links([{label: "공식 발표", url: metric.url}]));
  return card;
}

export function render(doc) {
  const content = document.createDocumentFragment();
  const snapshot = node("div", "grid financial-grid");
  snapshot.append(...doc.snapshot.metrics.map(snapshotCard));
  content.append(node("h2", "section-title", doc.snapshot.period), snapshot);
  for (const {title, metrics} of doc.groups) {
    const grid = node("div", "grid");
    grid.append(...metrics.map(metricCard));
    content.append(node("h2", "section-title", title), grid);
  }
  return content;
}
