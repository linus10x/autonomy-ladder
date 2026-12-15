#!/usr/bin/env python3
"""SEO and AI-crawl checks for the static Autonomy Ladder site. Exits non-zero on failure."""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
ORIGIN = "https://autonomy-ladder.io"
# Search and assistant crawlers are named and allowed. Training crawlers are blocked.
# Every agent in ALLOW_BOTS must be able to fetch every sitemap URL.
ALLOW_BOTS = [
    "Googlebot",
    "Bingbot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "Claude-SearchBot",
    "Claude-User",
    "PerplexityBot",
    "Perplexity-User",
]
BLOCK_BOTS = ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended"]
BANNED = [re.compile(r"inwood", re.I), re.compile(r"75244"), re.compile(r"750M")]
errors = []


def fail(msg):
    errors.append(msg)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self._in_title = False
        self.meta = {}
        self.canonical = None
        self.ld = []
        self._in_ld = False
        self._buf = ""
        self.imgs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content", "")
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        elif tag == "script" and a.get("type") == "application/ld+json":
            self._in_ld = True
            self._buf = ""
        elif tag == "img":
            self.imgs.append(a.get("alt"))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_ld:
            self.ld.append(self._buf)
            self._in_ld = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_ld:
            self._buf += data


def is_gsc_file(path):
    """Search Console HTML-file check. Google requires this exact body, so it is not a page."""
    if not re.fullmatch(r"google[0-9a-f]+\.html", path.name):
        return False
    body = path.read_text(encoding="utf-8").strip()
    return body == f"google-site-verification: {path.name}"


class BodyFacts(HTMLParser):
    """Visible body text and hrefs. Skips script and style, including JSON-LD."""

    def __init__(self):
        super().__init__()
        self._skip = 0
        self._in_body = False
        self.parts = []
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "body":
            self._in_body = True
        if tag in ("script", "style"):
            self._skip += 1
        href = a.get("href")
        if self._in_body and not self._skip and href:
            self.hrefs.append(href)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag == "body":
            self._in_body = False

    def handle_data(self, data):
        if self._in_body and not self._skip:
            self.parts.append(data)


def _norm(text):
    return re.sub(r"\s+", " ", text).strip()


def _node_types(node):
    kind = node.get("@type")
    if isinstance(kind, str):
        return {kind}
    if isinstance(kind, list):
        return {item for item in kind if isinstance(item, str)}
    return set()


def _walk_nodes(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk_nodes(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_nodes(item)


def _offer_list(node):
    offers = node.get("offers")
    if isinstance(offers, dict):
        return [offers]
    if isinstance(offers, list):
        return [offer for offer in offers if isinstance(offer, dict)]
    return []


def paid_diagnostic_errors(where, html):
    """The $49 diagnostic must be a Product or SoftwareApplication built from visible copy.

    priceCurrency USD is the ISO code for the visible "$". availability InStock is the
    existing pricing Offer, matching copy that the item is sold and available now.
    """
    facts = BodyFacts()
    facts.feed(html)
    visible = _norm("".join(facts.parts))
    hrefs = set(facts.hrefs)
    page = Page()
    page.feed(html)
    paid = []
    for blob in page.ld:
        try:
            data = json.loads(blob)
        except json.JSONDecodeError:
            continue
        for node in _walk_nodes(data):
            if not (_node_types(node) & {"Product", "SoftwareApplication"}):
                continue
            for offer in _offer_list(node):
                if offer.get("price") in ("49", 49):
                    paid.append((node, offer))
    if not paid:
        return [f"{where}: missing Product or SoftwareApplication JSON-LD for the $49 diagnostic"]
    problems = []
    for node, offer in paid:
        name = node.get("name")
        if not isinstance(name, str) or _norm(name) not in visible:
            problems.append(f"{where}: $49 product name is not in the visible copy")
        description = node.get("description")
        if not isinstance(description, str) or not _norm(description) or _norm(description) not in visible:
            problems.append(f"{where}: $49 product description is not in the visible copy")
        if "Offer" not in _node_types(offer):
            problems.append(f"{where}: $49 offer must use @type Offer")
        if offer.get("priceCurrency") != "USD":
            problems.append(f"{where}: $49 offer priceCurrency must be USD")
        if offer.get("availability") != "https://schema.org/InStock":
            problems.append(f"{where}: $49 offer availability must be InStock")
        url = offer.get("url")
        if not isinstance(url, str) or url not in hrefs:
            problems.append(f"{where}: $49 offer url is not a link on the page")
    return problems


def normalize_agent(token):
    """Normalize a robots.txt user-agent token the way Google matches it.

    Matching is case-insensitive. A trailing '*' and a '/version' suffix are
    ignored, so 'Googlebot*', 'Googlebot/1.2' and 'googlebot' are the same
    crawler. The catch-all '*' stays '*'.
    """
    token = token.strip().lower()
    if token == "*":
        return "*"
    token = token.rstrip("*")
    token = token.split("/", 1)[0].strip()
    return token or "*"


def parse_robots(text):
    """Map a normalized user-agent to its Allow and Disallow rules.

    Names are normalized the way Google matches them: case-insensitive, with a
    trailing '*' and any '/version' suffix ignored. So 'Googlebot*',
    'Googlebot/1.2' and 'googlebot' share one group and their rules combine.
    A Sitemap line does not end a group. Google ignores it while parsing groups,
    so user-agent lines with no Allow or Disallow between them share rules.
    """
    groups = {}
    agents = []
    rules = []
    started = False

    def flush():
        if not agents:
            return
        for agent in agents:
            groups.setdefault(agent, []).extend(rules)

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            if started:
                flush()
                agents = []
                rules = []
                started = False
            if value:
                agents.append(normalize_agent(value))
        elif key in ("allow", "disallow"):
            if not agents:
                continue
            started = True
            if value.startswith("/"):
                rules.append((key, value))
    flush()
    return groups


def _rule_matches(pattern, target):
    """Google's robots path match: anchored at the start, '$' only at the end, '*' any run."""
    parts = ["^"]
    for i, ch in enumerate(pattern):
        if ch == "*":
            parts.append(".*")
        elif ch == "$" and i == len(pattern) - 1:
            parts.append("$")
        else:
            parts.append(re.escape(ch))
    return re.search("".join(parts), target) is not None


def _url_target(url):
    parsed = urlsplit(url.strip())
    path = parsed.path or "/"
    if parsed.query:
        return path + "?" + parsed.query
    return path


def blocking_disallow(rules, target):
    """Return the winning Disallow pattern, or None when the URL may be fetched.

    Priority is the pattern length. A Disallow wins only when it is strictly longer
    than the longest matching Allow, which is how Google's parser breaks ties.
    """
    allow_len = 0
    disallow_len = 0
    disallow_pattern = None
    for kind, pattern in rules:
        if not _rule_matches(pattern, target):
            continue
        length = len(pattern)
        if kind == "allow" and length > allow_len:
            allow_len = length
        elif kind == "disallow" and length > disallow_len:
            disallow_len = length
            disallow_pattern = pattern
    if disallow_len > allow_len:
        return disallow_pattern
    return None


def sitemap_robots_conflicts(robots_text, urls, agents=None):
    """Return (agent, url, pattern) when an indexing crawler cannot fetch a sitemap URL.

    Training-crawler groups are not consulted. A named agent uses its own group
    when the file has one, including groups written as 'Googlebot*' or
    'Googlebot/1.2', and the '*' group otherwise. An empty specific group
    allows the URL and does not inherit '*', matching Google's robots.txt parser.
    """
    if agents is None:
        agents = ALLOW_BOTS
    groups = parse_robots(robots_text)
    found = []
    for url in sorted(set(urls)):
        target = _url_target(url)
        for agent in agents:
            rules = groups.get(normalize_agent(agent))
            if rules is None:
                rules = groups.get("*", [])
            pattern = blocking_disallow(rules, target)
            if pattern is not None:
                found.append((agent, url, pattern))
    return found


def main():
    pages = sorted(
        p for p in ROOT.rglob("*.html")
        if ".git" not in p.parts and "tools" not in p.parts and not is_gsc_file(p)
    )
    titles = {}
    locs = set()
    for f in pages:
        raw = f.read_text(encoding="utf-8")
        p = Page()
        p.feed(raw)
        where = f.relative_to(ROOT).as_posix()
        if not p.title.strip():
            fail(f"{where}: missing title")
        titles.setdefault(p.title.strip(), []).append(where)
        desc = p.meta.get("description", "")
        if not 50 <= len(desc) <= 170:
            fail(f"{where}: meta description length {len(desc)}")
        noindex = "noindex" in p.meta.get("robots", "")
        if not p.canonical or not p.canonical.startswith(ORIGIN):
            fail(f"{where}: canonical {p.canonical!r}")
        elif not noindex:
            locs.add(p.canonical)
        for key in ("og:title", "og:description", "og:url", "og:image", "twitter:card", "twitter:title", "twitter:description", "twitter:image"):
            if not p.meta.get(key):
                fail(f"{where}: missing {key}")
        if p.meta.get("og:image") and not p.meta.get("og:image:alt"):
            fail(f"{where}: missing og:image:alt")
        if p.meta.get("og:url") and p.meta.get("og:url") != p.canonical:
            fail(f"{where}: og:url does not match canonical")
        for alt in p.imgs:
            if not alt:
                fail(f"{where}: img missing alt")
        for blob in p.ld:
            try:
                json.loads(blob)
            except json.JSONDecodeError as e:
                fail(f"{where}: JSON-LD {e}")
        for rx in BANNED:
            if rx.search(raw) and "750M" not in rx.pattern:
                fail(f"{where}: banned pattern {rx.pattern}")

    for title, ws in titles.items():
        if len(ws) > 1:
            fail(f"duplicate title {title!r}: {ws}")

    robots = (ROOT / "robots.txt").read_text()
    for bot in ALLOW_BOTS:
        if not re.search(rf"User-agent: {bot}\nAllow: /\n", robots):
            fail(f"robots.txt does not allow {bot}")
    for bot in BLOCK_BOTS:
        if not re.search(rf"User-agent: {bot}\nDisallow: /\n", robots):
            fail(f"robots.txt does not block training crawler {bot}")
    if "Sitemap: https://autonomy-ladder.io/sitemap.xml" not in robots:
        fail("robots.txt does not list the sitemap")
    sm = (ROOT / "sitemap.xml").read_text()
    sm_locs = set(re.findall(r"<loc>(.*?)</loc>", sm))
    for agent, url, pattern in sitemap_robots_conflicts(robots, sm_locs):
        fail(f"sitemap URL {url} matches robots.txt Disallow: {pattern} for {agent}")
    if sm_locs != locs:
        fail(f"sitemap mismatch missing {sorted(locs - sm_locs)} extra {sorted(sm_locs - locs)}")
    llms = (ROOT / "llms.txt").read_text()
    full = (ROOT / "llms-full.txt").read_text()
    if not llms.startswith("# ") or not full.startswith("# "):
        fail("llms files must start with an H1")
    if "llms-full.txt" not in llms:
        fail("llms.txt does not link llms-full.txt")
    for url in locs:
        if url not in llms:
            fail(f"llms.txt missing {url}")
        if url not in full:
            fail(f"llms-full.txt missing {url}")
    for rx in BANNED:
        if rx.search(llms) or rx.search(full) or rx.search(robots):
            fail(f"crawl file matches {rx.pattern}")
    pricing = (ROOT / "pricing" / "index.html").read_text()
    if '"@type": "Product"' not in pricing or '"price": "0"' not in pricing:
        fail("pricing page missing the $0 Product offers")
    # The only paid offer is the $49 Scored Diagnostic + Board Brief (live
    # since 2026-11-04, Stripe link on this page). Any other paid price fails.
    for price in re.findall(r'"price":\s*"([^"]+)"', pricing):
        if price not in ("0", "49"):
            fail(f"pricing page has an unexpected paid Product price {price}")
    product = (ROOT / "product" / "index.html").read_text(encoding="utf-8")
    for rel, html in (("product/index.html", product), ("pricing/index.html", pricing)):
        for msg in paid_diagnostic_errors(rel, html):
            fail(msg)
    if errors:
        print("\n".join(errors))
        return 1
    print(f"all checks passed: {len(pages)} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
