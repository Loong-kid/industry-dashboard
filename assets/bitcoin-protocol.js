const kst = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short",
});
const specStatuses = { Draft: "초안", Complete: "명세 완료", Deployed: "배포됨", Closed: "종료" };

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function link(text, url, className) {
  const a = el("a", className, text);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function time(iso) {
  const node = el("time", "", kst.format(new Date(iso)));
  node.dateTime = iso;
  return node;
}

function status(text, tone) {
  return el("span", `btc-protocol-status ${tone || ""}`, text);
}

function renderPullRequest(pr, release) {
  const item = el("li", "btc-protocol-pr");
  const header = el("div", "btc-protocol-pr-head");
  header.append(link(pr.title, pr.url, "btc-protocol-pr-title"));
  const label = pr.state === "merged" ? "병합됨" : pr.state === "closed" ? "종료 · 미병합" : pr.draft ? "초안 PR" : "열림";
  header.append(status(label, pr.state));
  const repo = pr.kind === "spec" ? "BIP 문서 PR" : pr.kind === "experiment" ? "Core 실험 PR" : "Core 관련 PR";
  const details = el("p", "btc-protocol-meta");
  details.append(`${repo} · ${pr.repo} #${pr.number} · 최근 활동 `, time(pr.updated_at));
  const commit = el("p", "btc-protocol-commit");
  commit.append(link(pr.head.slice(0, 8), pr.head_url, "btc-protocol-sha"), " ", pr.head_title, " · ", time(pr.head_at));
  const review = el("p", "btc-protocol-meta btc-protocol-review");
  review.append(link(`커밋 ${pr.commits}개`, pr.commits_url),
    ` · 댓글 ${pr.comments}개 · 공식 리뷰 승인 ${pr.reviews.head_approvals}건(현재 커밋) · 변경 요청 ${pr.reviews.changes_requested}건`);
  if (pr.reviews.older_approvals) review.append(` · 이전 커밋 승인 ${pr.reviews.older_approvals}건`);
  item.append(header, details, commit, review);
  if (pr.latest_release_includes_merge != null) {
    const result = pr.latest_release_includes_merge ? "병합 커밋 포함" : "병합 커밋 미포함";
    item.append(el("p", "btc-protocol-meta", `${release.tag} · ${result}`));
  }
  return item;
}

function renderTopic(topic, release) {
  const card = el("section", "card btc-protocol-topic");
  const header = el("div", "btc-protocol-topic-head");
  const spec = topic.spec;
  header.append(el("h3", "", topic.title), status(spec ? specStatuses[spec.status] || spec.status : "제안 PR", "spec"));
  card.append(header, el("p", "btc-protocol-description", topic.description));
  if (spec) {
    const links = el("div", "btc-protocol-spec");
    links.append(link(`BIP ${spec.number} 원문`, spec.url), link("문서 커밋 이력", spec.history_url));
    const last = el("p", "btc-protocol-commit");
    last.append("문서 최신 커밋 ", link(spec.sha.slice(0, 8), spec.commit_url, "btc-protocol-sha"), " ", spec.commit_title, " · ", time(spec.commit_at));
    card.append(links, last);
  }

  const core = topic.pull_requests.filter((pr) => pr.repo === "bitcoin/bitcoin");
  const merged = core.filter((pr) => pr.state === "merged");
  const released = merged.filter((pr) => pr.latest_release_includes_merge);
  const stages = el("dl", "btc-protocol-stages");
  for (const [name, value] of [
    ["Core 관련 PR", core.length ? `열림 ${core.filter((pr) => pr.state === "open").length} · 미병합 종료 ${core.filter((pr) => pr.state === "closed").length}` : "추적 중인 PR 없음"],
    ["Core 병합", `${merged.length}건`],
    ["최신 정식 릴리스", `병합 커밋 ${released.length}건 포함`],
    ["메인넷 활성화", "공식 근거 미확인"],
  ]) {
    const stage = el("div");
    stage.append(el("dt", "", name), el("dd", "", value));
    stages.append(stage);
  }
  card.append(stages);

  const active = topic.pull_requests.filter((pr) => pr.state !== "closed");
  const closed = topic.pull_requests.filter((pr) => pr.state === "closed");
  if (active.length) {
    const list = el("ul", "btc-protocol-list");
    active.forEach((pr) => list.append(renderPullRequest(pr, release)));
    card.append(list);
  }
  if (closed.length) {
    const details = el("details", "btc-protocol-archive");
    const list = el("ul", "btc-protocol-list");
    closed.forEach((pr) => list.append(renderPullRequest(pr, release)));
    details.append(el("summary", "", `종료 · 미병합 PR ${closed.length}건`), list);
    card.append(details);
  }
  return card;
}

export function renderBitcoinProtocol(doc) {
  const section = el("div", "btc-protocol");
  if (!doc) {
    section.append(el("p", "card", "아직 수집된 프로토콜 업데이트가 없습니다."));
    return section;
  }
  const release = doc.latest_core_release;
  const info = el("div", "card btc-protocol-info");
  const releaseLine = el("p");
  releaseLine.append("Bitcoin Core 최신 정식 릴리스 ", link(release.tag, release.url), " · ", time(release.published_at));
  const fetchLine = el("p", "btc-protocol-meta");
  fetchLine.append("GitHub 확인 ", time(doc.fetched_at), " (한국시간) · 매일 오전 9시 45분 갱신");
  info.append(releaseLine, fetchLine, el("p", "btc-protocol-meta", "메인넷 활성화는 공식 배포 근거를 별도로 확인해야 합니다. 승인·변경 요청은 GitHub 공식 리뷰 기준이며, 댓글로 남긴 ACK·NACK은 각 PR에서 확인할 수 있습니다."));
  section.append(info, ...doc.topics.map((topic) => renderTopic(topic, release)));
  return section;
}
