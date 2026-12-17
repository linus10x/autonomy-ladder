"""Guards for sitemap/robots conflicts and the $49 diagnostic JSON-LD."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tools.check_seo as check_seo


def conflicts(robots, urls, agents=None):
    return check_seo.sitemap_robots_conflicts(robots, urls, agents)


class SitemapRobotsTests(unittest.TestCase):
    def test_training_crawler_disallow_does_not_block_sitemap_urls(self):
        robots = """
User-agent: *
Allow: /

User-agent: Googlebot
Allow: /

User-agent: GPTBot
Disallow: /

User-agent: ClaudeBot
Disallow: /
"""
        urls = [
            "https://autonomy-ladder.io/",
            "https://autonomy-ladder.io/pricing",
            "https://autonomy-ladder.io/product",
        ]
        self.assertEqual(conflicts(robots, urls, agents=["Googlebot", "Bingbot"]), [])

    def test_indexing_disallow_fails_when_it_matches_a_sitemap_url(self):
        robots = """
User-agent: *
Allow: /

User-agent: Googlebot
Disallow: /pricing
"""
        found = conflicts(
            robots,
            ["https://autonomy-ladder.io/pricing", "https://autonomy-ladder.io/product"],
            agents=["Googlebot"],
        )
        self.assertEqual(
            found, [("Googlebot", "https://autonomy-ladder.io/pricing", "/pricing")]
        )

    def test_specific_allow_overrides_star_disallow(self):
        robots = """
User-agent: *
Disallow: /

User-agent: Googlebot
Allow: /
"""
        self.assertEqual(
            conflicts(robots, ["https://autonomy-ladder.io/pricing"], agents=["Googlebot"]),
            [],
        )

    def test_star_disallow_applies_when_the_bot_has_no_group(self):
        robots = "User-agent: *\nDisallow: /product\nAllow: /\n"
        found = conflicts(
            robots,
            ["https://autonomy-ladder.io/product", "https://autonomy-ladder.io/pricing"],
            agents=["Googlebot"],
        )
        self.assertEqual(
            found, [("Googlebot", "https://autonomy-ladder.io/product", "/product")]
        )

    def test_longer_allow_beats_shorter_disallow(self):
        robots = "User-agent: *\nDisallow: /\nAllow: /pricing$\n"
        found = conflicts(
            robots,
            ["https://autonomy-ladder.io/pricing", "https://autonomy-ladder.io/"],
            agents=["*"],
        )
        self.assertEqual(found, [("*", "https://autonomy-ladder.io/", "/")])

    def test_equal_length_allow_wins(self):
        robots = "User-agent: *\nDisallow: /docs\nAllow: /docs\n"
        self.assertEqual(
            conflicts(robots, ["https://autonomy-ladder.io/docs"], agents=["*"]),
            [],
        )

    def test_end_anchor_does_not_block_longer_paths(self):
        robots = "User-agent: *\nDisallow: /product$\n"
        found = conflicts(
            robots,
            [
                "https://autonomy-ladder.io/product",
                "https://autonomy-ladder.io/product/extra",
            ],
            agents=["*"],
        )
        self.assertEqual(
            found, [("*", "https://autonomy-ladder.io/product", "/product$")]
        )

    def test_longer_wildcard_disallow_beats_shorter_allow(self):
        # Google spec: /page.htm matches allow /page and disallow /*.htm.
        robots = "User-agent: *\nAllow: /page\nDisallow: /*.htm\n"
        found = conflicts(robots, ["https://example.com/page.htm"], agents=["*"])
        self.assertEqual(found, [("*", "https://example.com/page.htm", "/*.htm")])

    def test_same_length_wildcard_allow_wins(self):
        # /page and /*.ph are the same length; Allow wins for /page.php5.
        robots = "User-agent: *\nAllow: /page\nDisallow: /*.ph\n"
        self.assertEqual(
            conflicts(robots, ["https://example.com/page.php5"], agents=["*"]),
            [],
        )

    def test_query_string_is_part_of_the_match(self):
        robots = "User-agent: *\nDisallow: /*.php$\n"
        blocked = conflicts(robots, ["https://example.com/file.php"], agents=["*"])
        allowed = conflicts(robots, ["https://example.com/file.php?x=1"], agents=["*"])
        self.assertEqual(blocked, [("*", "https://example.com/file.php", "/*.php$")])
        self.assertEqual(allowed, [])

    def test_dollar_allow_is_more_specific_than_root_disallow(self):
        robots = "User-agent: *\nAllow: /$\nDisallow: /\n"
        found = conflicts(
            robots,
            ["https://autonomy-ladder.io/", "https://autonomy-ladder.io/pricing"],
            agents=["*"],
        )
        self.assertEqual(
            found, [("*", "https://autonomy-ladder.io/pricing", "/")]
        )

    def test_comments_are_ignored(self):
        robots = """
# comment
User-agent: Googlebot # search
Disallow: /pricing # hide pricing
Allow: /
"""
        found = conflicts(
            robots, ["https://autonomy-ladder.io/pricing"], agents=["Googlebot"]
        )
        self.assertEqual(
            found, [("Googlebot", "https://autonomy-ladder.io/pricing", "/pricing")]
        )

    def test_sitemap_line_does_not_end_a_group(self):
        robots = """
User-agent: Googlebot
Sitemap: https://autonomy-ladder.io/sitemap.xml
Disallow: /pricing
"""
        found = conflicts(
            robots, ["https://autonomy-ladder.io/pricing"], agents=["Googlebot"]
        )
        self.assertEqual(
            found, [("Googlebot", "https://autonomy-ladder.io/pricing", "/pricing")]
        )

    def test_trailing_star_group_combines_with_named_group(self):
        robots = """
User-agent: Googlebot
Allow: /

User-agent: Googlebot*
Disallow: /pricing
"""
        found = conflicts(
            robots, ["https://autonomy-ladder.io/pricing"], agents=["Googlebot"]
        )
        self.assertEqual(
            found, [("Googlebot", "https://autonomy-ladder.io/pricing", "/pricing")]
        )

    def test_version_suffix_group_combines_with_named_group(self):
        robots = """
User-agent: googlebot
Allow: /

User-agent: Googlebot/1.2
Disallow: /pricing
"""
        found = conflicts(
            robots, ["https://autonomy-ladder.io/pricing"], agents=["Googlebot"]
        )
        self.assertEqual(
            found, [("Googlebot", "https://autonomy-ladder.io/pricing", "/pricing")]
        )

    def test_live_sitemap_urls_are_allowed_for_indexing_crawlers(self):
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        urls = re.findall(
            r"<loc>(.*?)</loc>", (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        )
        self.assertEqual(conflicts(robots, urls), [])
        self.assertEqual(len(urls), 24)

    def test_robots_names_search_bots_blocks_training_and_lists_sitemap(self):
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        for bot in (
            "Googlebot",
            "Bingbot",
            "OAI-SearchBot",
            "Claude-SearchBot",
            "PerplexityBot",
        ):
            self.assertIn(f"User-agent: {bot}\nAllow: /\n", robots)
        for bot in ("GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended"):
            self.assertIn(f"User-agent: {bot}\nDisallow: /\n", robots)
        self.assertIn("Sitemap: https://autonomy-ladder.io/sitemap.xml", robots)


class PaidDiagnosticTests(unittest.TestCase):
    def test_invented_description_fails(self):
        html = """
        <html><head>
        <script type="application/ld+json">
        {"@context":"https://schema.org","@type":"Product",
         "name":"Scored Diagnostic + Board Brief",
         "description":"Invented SLA of 99.9 percent",
         "offers":{"@type":"Offer","price":"49","priceCurrency":"USD",
                   "availability":"https://schema.org/InStock",
                   "url":"https://autonomy-ladder.io/pricing"}}
        </script>
        </head><body>
        <p>Scored Diagnostic + Board Brief</p>
        <a href="https://autonomy-ladder.io/pricing">Pricing</a>
        </body></html>
        """
        errs = check_seo.paid_diagnostic_errors("fixture", html)
        self.assertTrue(any("description" in err for err in errs))

    def test_visible_copy_passes(self):
        sentence = "The one paid item is $49, one time."
        html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@context":"https://schema.org","@type":"Product",
         "name":"Scored Diagnostic + Board Brief",
         "description":"{sentence}",
         "offers":{{"@type":"Offer","price":"49","priceCurrency":"USD",
                   "availability":"https://schema.org/InStock",
                   "url":"https://autonomy-ladder.io/pricing"}}}}
        </script>
        </head><body>
        <h3>Scored Diagnostic + Board Brief</h3>
        <p>{sentence}</p>
        <a href="https://autonomy-ladder.io/pricing">Pricing</a>
        </body></html>
        """
        self.assertEqual(check_seo.paid_diagnostic_errors("fixture", html), [])

    def test_missing_product_fails(self):
        html = "<html><body><p>No offer here.</p></body></html>"
        errs = check_seo.paid_diagnostic_errors("fixture", html)
        self.assertTrue(any("missing Product or SoftwareApplication" in err for err in errs))

    def test_live_product_and_pricing_pages(self):
        for rel in ("product/index.html", "pricing/index.html"):
            html = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(check_seo.paid_diagnostic_errors(rel, html), [])


class AliasAndFormTests(unittest.TestCase):
    def test_direct_kit_post_fails(self):
        html = """
        <form action="https://app.kit.com/forms/9506738/subscriptions" method="post">
          <input name="email_address" type="email">
        </form>
        """
        errs = check_seo.lead_form_problems("fixture", html)
        self.assertTrue(any("Kit" in err for err in errs))

    def test_padding_pattern_is_required(self):
        html = """
        <form action="/api/leads" method="post">
          <input id="name" name="name" type="text" required pattern=".*" aria-describedby="name-error">
          <p class="field-error" id="name-error" role="alert"></p>
          <input id="email" name="email" type="email" required pattern=".*" aria-describedby="email-error">
          <p class="field-error" id="email-error" role="alert"></p>
          <input id="company" name="company" type="text" required pattern=".*" aria-describedby="company-error">
          <p class="field-error" id="company-error" role="alert"></p>
          <input id="role" name="role" type="text" required pattern=".*" aria-describedby="role-error">
          <p class="field-error" id="role-error" role="alert"></p>
          <input id="firm_type" name="firm_type" type="text" required pattern=".*" aria-describedby="firm_type-error">
          <p class="field-error" id="firm_type-error" role="alert"></p>
          <select id="interest" name="interest" required aria-describedby="interest-error"></select>
          <p class="field-error" id="interest-error" role="alert"></p>
        </form>
        <script src="/assets/form-validate.js"></script>
        """
        errs = check_seo.lead_form_problems("fixture", html)
        self.assertTrue(any("whitespace" in err for err in errs))

    def test_three_hosts_and_required_fields(self):
        code = check_seo.main()
        self.assertEqual(code, 0, "\n".join(check_seo.errors))


if __name__ == "__main__":
    unittest.main()
