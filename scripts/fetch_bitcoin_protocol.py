"""Track public Bitcoin quantum-resistance proposals and Bitcoin Core PRs."""

from datetime import datetime, timezone
from pathlib import Path
import os
import re
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

from fetch_cpu_companies import save

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/bitcoin/protocol_updates.json"
API = "https://api.github.com"
WEB = "https://github.com"
RAW = "https://raw.githubusercontent.com"
CORE = "bitcoin/bitcoin"
BIPS = "bitcoin/bips"
TOPICS = (
    {
        "id": "p2mr", "title": "BIP 360 · P2MR", "bip": 360,
        "description": "공개키가 장기간 노출되는 위험을 줄이기 위한 새 출력 형식입니다.",
        "search": 'P2MR OR "BIP 360" OR BIP360', "pattern": r"\b(?:P2MR|BIP[ -]?360)\b",
        "pinned": ((BIPS, 2388, "spec"),),
    },
    {
        "id": "mldsa", "title": "ML-DSA-65 · 양자내성 서명", "bip": None,
        "description": "P2MR에서 양자내성 서명으로 거래를 승인하는 별도 제안입니다.",
        "search": '"ML-DSA"', "pattern": r"\bML-DSA\b",
        "pinned": ((BIPS, 2398, "spec"), (CORE, 37107, "experiment")),
    },
    {
        "id": "migration", "title": "BIP 361 · 기존 서명에서 전환", "bip": 361,
        "description": "양자내성 방식 도입 후 기존 ECDSA·Schnorr 서명을 단계적으로 제한하는 제안입니다.",
        "search": '"BIP 361" OR BIP361', "pattern": r"\bBIP[ -]?361\b",
        "pinned": (),
    },
)


def github_session():
    session = requests.Session()
    session.headers.update({"User-Agent": "industry-dashboard-bitcoin-protocol"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
    return session


def github(session, resource, **params):
    response = session.get(f"{API}/{resource}", params=params, timeout=25)
    response.raise_for_status()
    return response.json()


def spec_document(session, number):
    path = f"bip-{number:04d}.mediawiki"
    change, = github(session, f"repos/{BIPS}/commits", path=path, per_page=1)
    sha = change["sha"]
    # Read the file at the same revision as its commit metadata.
    response = requests.get(f"{RAW}/{BIPS}/{sha}/{path}", timeout=25)
    response.raise_for_status()
    status = re.search(r"^\s*Status:\s*([^\r\n]+)", response.text, re.M)
    if not status:
        raise ValueError(f"BIP {number} has no status")
    return {
        "number": number, "status": status[1].strip(),
        "url": f"{WEB}/{BIPS}/blob/master/{path}",
        "history_url": f"{WEB}/{BIPS}/commits/master/{path}",
        "sha": sha, "commit_url": f"{WEB}/{BIPS}/commit/{sha}",
        "commit_at": change["commit"]["committer"]["date"],
        "commit_title": change["commit"]["message"].splitlines()[0],
    }


def review_summary(reviews, head):
    """Count each reviewer's latest formal opinion and distinguish outdated approvals."""
    latest = {}
    for review in reviews:
        state = review["state"]
        if state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED") and review.get("user"):
            latest[review["user"]["id"]] = review
    approvals = [review for review in latest.values() if review["state"] == "APPROVED"]
    current = sum(review["commit_id"] == head for review in approvals)
    return {
        "head_approvals": current, "older_approvals": len(approvals) - current,
        "changes_requested": sum(review["state"] == "CHANGES_REQUESTED" for review in latest.values()),
    }


def pull_request(session, repo, number, kind, release):
    resource = f"repos/{repo}/pulls/{number}"
    pr = github(session, resource)
    url, head = pr["html_url"], pr["head"]["sha"]
    commit = github(session, f"repos/{repo}/commits/{head}")["commit"]
    reviews = []
    for page in range(1, 11):
        batch = github(session, f"{resource}/reviews", per_page=100, page=page)
        reviews.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise ValueError(f"Review pagination limit reached for {repo}#{number}")

    merged = pr["merged"]
    state = "merged" if merged else pr["state"]
    included = None
    if merged and repo == CORE:
        if not pr["merge_commit_sha"]:
            raise ValueError(f"Merged Core PR #{number} has no merge commit")
        tag = quote(release["tag"], safe="")
        comparison = github(session, f"repos/{CORE}/compare/{pr['merge_commit_sha']}...{tag}", per_page=1)
        included = comparison["status"] in ("ahead", "identical")
    return {
        "repo": repo, "number": number, "kind": kind, "title": pr["title"],
        "state": state, "draft": pr["draft"], "url": url,
        "head": head, "head_url": f"{url}/commits/{head}", "commits_url": f"{url}/commits",
        "head_title": commit["message"].splitlines()[0], "head_at": commit["committer"]["date"],
        "commits": pr["commits"], "comments": pr["comments"] + pr["review_comments"],
        "updated_at": pr["updated_at"], "merged_at": pr["merged_at"],
        "reviews": review_summary(reviews, head), "latest_release_includes_merge": included,
    }


def discover(session, topic):
    """Discover recent Core PRs only when their title directly identifies a tracked topic."""
    terms = topic["search"].split(" OR ")
    query = " OR ".join(f"repo:{CORE} is:pr in:title {term}" for term in terms)
    result = github(session, "search/issues", q=query, sort="updated", order="desc", per_page=30)
    if result["incomplete_results"]:
        raise ValueError(f"Incomplete Core PR search for {topic['id']}")
    return [item["number"] for item in result["items"]
            if item["repository_url"] == f"{API}/repos/{CORE}"
            and re.search(topic["pattern"], item["title"], re.I)][:6]


def collect(session, now):
    result = github(session, f"repos/{CORE}/releases/latest")
    release = {"tag": result["tag_name"], "url": result["html_url"], "published_at": result["published_at"]}
    topics, prs = [], {}
    for topic in TOPICS:
        links = {(repo, number): kind for repo, number, kind in topic["pinned"]}
        for number in discover(session, topic):
            links.setdefault((CORE, number), "implementation")
        items = []
        for (repo, number), kind in links.items():
            key = (repo, number, kind)
            if key not in prs:
                prs[key] = pull_request(session, repo, number, kind, release)
            items.append(prs[key])
        items.sort(key=lambda item: (item["kind"] == "spec", item["state"] != "closed", item["updated_at"]), reverse=True)
        spec = spec_document(session, topic["bip"]) if topic["bip"] else None
        topics.append({"id": topic["id"], "title": topic["title"], "description": topic["description"],
                       "spec": spec, "pull_requests": items})
    day = now.astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
    return {"id": OUT.stem, "name": "비트코인 양자내성 업데이트", "updated": day, "fetched": day,
            "fetched_at": now.isoformat(), "stale_days": 3, "latest_core_release": release, "topics": topics}


if __name__ == "__main__":
    with github_session() as session:
        doc = collect(session, datetime.now(timezone.utc))
    save(OUT, doc)
    print(f"{OUT.stem}: {sum(len(topic['pull_requests']) for topic in doc['topics'])} PRs, {doc['updated']}")
