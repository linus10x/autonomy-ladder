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


HOSTS = [
    {
        "origin": "https://autonomy-ladder.io",
        "root": ROOT,
        "skip": {"sites", "tools", "tests", "functions", "workers", "shared", "ops", ".github"},
        "primary": True,
    },
    {
        "origin": "https://autonomy-ladder.com",
        "root": ROOT / "sites" / "autonomy-ladder.com",
        "skip": set(),
        "primary": False,
    },
    {
        "origin": "https://autonomyladder.io",
        "root": ROOT / "sites" / "autonomyladder.io",
        "skip": set(),
        "primary": False,
    },
]


def _host_pages(spec):
    root = spec["root"]
    pages = []
    for path in sorted(root.rglob("*.html")):
        if ".git" in path.parts or is_gsc_file(path):
            continue
        rel = path.relative_to(root)
        if spec["skip"] & set(rel.parts):
            continue
        pages.append(path)
    return pages


def pattern_rejects_padding(pattern):
    if not pattern:
        return False
    return "(?=\\S)" in pattern or pattern.startswith("\\S") or "[^\\s" in pattern


class LeadFormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self._form = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self._form = {"action": a.get("action") or "", "fields": [], "errors": set()}
            self.forms.append(self._form)
        elif self._form is not None and tag in ("input", "select", "textarea"):
            self._form["fields"].append({
                "name": a.get("name") or "",
                "type": (a.get("type") or ("select" if tag == "select" else "text")).lower(),
                "required": "required" in a,
                "pattern": a.get("pattern") or "",
                "describedby": a.get("aria-describedby") or "",
            })
        elif self._form is not None and tag == "p" and "field-error" in (a.get("class") or "").split():
            if a.get("role") == "alert" and a.get("id"):
                self._form["errors"].add(a.get("id"))

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None


LEAD_REQUIRED = {
    "/api/leads": [
        ("name", "text"),
        ("email", "email"),
        ("company", "text"),
        ("role", "text"),
        ("firm_type", "text"),
        ("interest", "select"),
    ],
    "/api/subscribe": [
        ("first_name", "text"),
        ("email_address", "email"),
        ("fields[company]", "text"),
        ("fields[role]", "select"),
        ("fields[firm_type]", "select"),
    ],
}


def lead_form_problems(where, html):
    parser = LeadFormParser()
    parser.feed(html)
    problems = []
    saw_lead = False
    for form in parser.forms:
        action = form["action"]
        if "kit.com" in action:
            problems.append(f"{where}: lead form posts to Kit before the server check")
            continue
        emailish = any(field["type"] == "email" or field["name"] in ("email", "email_address") for field in form["fields"])
        if action not in LEAD_REQUIRED:
            if emailish:
                problems.append(f"{where}: email form action {action!r} is not a validating endpoint")
            continue
        saw_lead = True
        by_name = {field["name"]: field for field in form["fields"]}
        for name, kind in LEAD_REQUIRED[action]:
            field = by_name.get(name)
            if field is None:
                problems.append(f"{where}: form {action} missing {name}")
                continue
            if not field["required"]:
                problems.append(f"{where}: {name} is not required")
            if kind == "email" and field["type"] != "email":
                problems.append(f"{where}: {name} must be type=email")
            if kind != "select" and not pattern_rejects_padding(field["pattern"]):
                problems.append(f"{where}: {name} pattern does not reject surrounding whitespace")
            err_id = field["describedby"]
            if not err_id or err_id not in form["errors"]:
                problems.append(f"{where}: {name} has no inline error")
        if "/assets/form-validate.js" not in html:
            problems.append(f"{where}: lead form is missing form-validate.js")
    if saw_lead and not problems:
        return []
    return problems


def check_lead_forms(root=ROOT):
    problems = []
    for path in sorted(root.rglob("*.html")):
        if ".git" in path.parts or is_gsc_file(path):
            continue
        where = path.relative_to(root).as_posix()
        problems.extend(lead_form_problems(where, path.read_text(encoding="utf-8")))
    for rel in ("workers/leads.js", "functions/api/leads.js", "shared/subscribe-handler.js"):
        text = (root / rel).read_text(encoding="utf-8")
        if "if (!parsed.ok) return" not in text:
            problems.append(f"{rel} does not stop before save or forward when validation fails")
    subscribe = (root / "shared" / "subscribe-handler.js").read_text(encoding="utf-8")
    if subscribe.find("validateSubscribe(") < 0 or subscribe.find("validateSubscribe(") > subscribe.find("fetch("):
        problems.append("subscribe handler can forward to Kit before validateSubscribe")
    shared = (root / "shared" / "lead-fields.js").read_text(encoding="utf-8")
    if "cannot start or end with a space" not in shared:
        problems.append("shared/lead-fields.js does not reject surrounding whitespace")
    for key in ("name", "email", "company", "role", "firm_type"):
        if f'"{key}"' not in shared and f"'{key}'" not in shared:
            problems.append(f"shared/lead-fields.js does not mention {key}")
    return problems


def check_host(spec):
    origin = spec["origin"]
    host = urlsplit(origin).netloc
    root = spec["root"]
    problems = []
    titles = {}
    locs = set()
    pages = _host_pages(spec)
    if not pages:
        problems.append(f"{host}: no pages")
    for path in pages:
        raw = path.read_text(encoding="utf-8")
        page = Page()
        page.feed(raw)
        where = f"{host}/{path.relative_to(root).as_posix()}"
        if not page.title.strip():
            problems.append(f"{where}: missing title")
        titles.setdefault(page.title.strip(), []).append(where)
        desc = page.meta.get("description", "")
        if not 50 <= len(desc) <= 170:
            problems.append(f"{where}: meta description length {len(desc)}")
        noindex = "noindex" in page.meta.get("robots", "")
        canonical = page.canonical or ""
        if urlsplit(canonical).netloc != host:
            problems.append(f"{where}: canonical {canonical!r}")
        elif not noindex:
            locs.add(canonical)
        for key in ("og:title", "og:description", "og:url", "og:image", "twitter:card", "twitter:title", "twitter:description", "twitter:image"):
            if not page.meta.get(key):
                problems.append(f"{where}: missing {key}")
        if page.meta.get("og:image") and not page.meta.get("og:image:alt"):
            problems.append(f"{where}: missing og:image:alt")
        if page.meta.get("og:url") and page.meta.get("og:url") != page.canonical:
            problems.append(f"{where}: og:url does not match canonical")
        for alt in page.imgs:
            if not alt:
                problems.append(f"{where}: img missing alt")
        if not spec["primary"] and not page.ld:
            problems.append(f"{where}: missing JSON-LD")
        for blob in page.ld:
            try:
                json.loads(blob)
            except json.JSONDecodeError as exc:
                problems.append(f"{where}: JSON-LD {exc}")
            if not spec["primary"] and origin not in blob:
                problems.append(f"{where}: JSON-LD does not name {origin}")
        for rx in BANNED:
            if rx.search(raw) and "750M" not in rx.pattern:
                problems.append(f"{where}: banned pattern {rx.pattern}")
        if not spec["primary"]:
            if re.search(r"http-equiv\s*=\s*[\"']refresh", raw, re.I):
                problems.append(f"{where}: meta refresh is a redirect, not a standalone page")
            facts = BodyFacts()
            facts.feed(raw)
            if not any(href.startswith("https://autonomy-ladder.io/") for href in facts.hrefs):
                problems.append(f"{where}: does not link to autonomy-ladder.io")
    robots_path = root / "robots.txt"
    sitemap_path = root / "sitemap.xml"
    llms_path = root / "llms.txt"
    full_path = root / "llms-full.txt"
    for crawl in (robots_path, sitemap_path, llms_path, full_path):
        if not crawl.is_file():
            problems.append(f"{host}: missing {crawl.name}")
            return problems, locs, titles, len(pages)
    robots = robots_path.read_text(encoding="utf-8")
    for bot in ALLOW_BOTS:
        if not re.search(rf"User-agent: {bot}\nAllow: /\n", robots):
            problems.append(f"{host} robots.txt does not allow {bot}")
    for bot in BLOCK_BOTS:
        if not re.search(rf"User-agent: {bot}\nDisallow: /\n", robots):
            problems.append(f"{host} robots.txt does not block training crawler {bot}")
    sitemap_line = f"Sitemap: {origin}/sitemap.xml"
    if sitemap_line not in robots:
        problems.append(f"{host} robots.txt does not list {sitemap_line}")
    sm_locs = set(re.findall(r"<loc>(.*?)</loc>", sitemap_path.read_text(encoding="utf-8")))
    for agent, url, pattern in sitemap_robots_conflicts(robots, sm_locs):
        problems.append(f"{host} sitemap URL {url} matches robots.txt Disallow: {pattern} for {agent}")
    if sm_locs != locs:
        problems.append(f"{host} sitemap mismatch missing {sorted(locs - sm_locs)} extra {sorted(sm_locs - locs)}")
    llms = llms_path.read_text(encoding="utf-8")
    full = full_path.read_text(encoding="utf-8")
    if not llms.startswith("# ") or not full.startswith("# "):
        problems.append(f"{host} llms files must start with an H1")
    if "llms-full.txt" not in llms:
        problems.append(f"{host} llms.txt does not link llms-full.txt")
    for url in locs:
        if url not in llms:
            problems.append(f"{host} llms.txt missing {url}")
        if url not in full:
            problems.append(f"{host} llms-full.txt missing {url}")
    for rx in BANNED:
        if rx.search(llms) or rx.search(full) or rx.search(robots):
            problems.append(f"{host} crawl file matches {rx.pattern}")
    return problems, locs, titles, len(pages)


def main():
    errors.clear()
    titles = {}
    counts = []
    for spec in HOSTS:
        problems, _locs, host_titles, count = check_host(spec)
        for msg in problems:
            fail(msg)
        counts.append(f"{count} on {urlsplit(spec['origin']).netloc}")
        for title, where in host_titles.items():
            titles.setdefault(title, []).extend(where)
    for title, where in titles.items():
        if len(where) > 1:
            fail(f"duplicate title {title!r}: {where}")
    for msg in check_lead_forms():
        fail(msg)
    pricing = (ROOT / "pricing" / "index.html").read_text(encoding="utf-8")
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
    pages = sum(1 for _spec in HOSTS for _p in _host_pages(_spec))
    if errors:
        print("\n".join(errors))
        return 1
    print(f"all checks passed: {pages} pages ({', '.join(counts)})")
    return 0



if __name__ == "__main__":
    sys.exit(main())
