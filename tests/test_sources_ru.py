"""Offline unit tests for the v3 Russia live-discovery engine."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import fetch  # noqa: E402
import run  # noqa: E402
import sources_ru as sr  # noqa: E402


RU_LINK = "vless://uuid@1.2.3.4:443?security=reality&pbk=abc&sid=def&sni=vk.com&fp=chrome#RU"
XHTTP_LINK = "vless://uuid@1.2.3.4:443?type=xhttp&path=/x#X"
PLAIN_LINK = "vless://uuid@5.6.7.8:443#plain"
HY2_LINK = "hy2://token@1.2.3.4:443#HY2"
SS2022_LINK = "ss://2022-blake3-aes-128-gcm:abc@1.2.3.4:8388#SS"


def feed(base, count, start=0):
    """Return `count` unique links derived from `base` (dedup is intentional)."""
    head, sep, frag = base.partition('#')
    joiner = '&' if '?' in head else '?'
    return [f"{head}{joiner}n={i}{sep}{frag}" for i in range(start, start + count)]


class UrlHelpersTests(unittest.TestCase):
    def test_jsdelivr_mirror_simple_ref(self):
        url = "https://raw.githubusercontent.com/owner/repo/main/path/sub.txt"
        self.assertEqual(sr.github_raw_to_jsdelivr(url),
                         "https://cdn.jsdelivr.net/gh/owner/repo@main/path/sub.txt")

    def test_jsdelivr_mirror_refs_heads(self):
        url = "https://raw.githubusercontent.com/owner/repo/refs/heads/main/path/sub.txt"
        self.assertEqual(sr.github_raw_to_jsdelivr(url),
                         "https://cdn.jsdelivr.net/gh/owner/repo@main/path/sub.txt")

    def test_fetch_mirror_matches(self):
        self.assertEqual(fetch.jsdelivr_mirror(
            "https://raw.githubusercontent.com/o/r/main/a.txt"),
            "https://cdn.jsdelivr.net/gh/o/r@main/a.txt")

    def test_ssrf_guard_rejects_private_lan(self):
        for url in ("http://127.0.0.1:8080/sub", "http://10.0.0.5/sub",
                    "http://192.168.1.10/sub", "http://169.254.169.254/latest/meta",
                    "file:///etc/passwd", "http://localhost/sub"):
            with self.subTest(url=url):
                self.assertFalse(sr.safe_discovery_url(url))
                self.assertFalse(fetch.safe_url(url))

    def test_ssrf_guard_allows_public(self):
        self.assertTrue(sr.safe_discovery_url("https://raw.githubusercontent.com/o/r/main/a.txt"))
        self.assertTrue(fetch.safe_url("https://example.com/sub"))

    def test_norm_url_blob_to_raw(self):
        self.assertEqual(
            sr.norm_url("https://github.com/o/r/blob/main/sub.txt"),
            "https://raw.githubusercontent.com/o/r/main/sub.txt")


class SniAndTraitsTests(unittest.TestCase):
    def test_ru_sni_suffix(self):
        self.assertTrue(sr.is_ru_whitelist_sni("sub.vk.com"))
        self.assertTrue(sr.is_ru_whitelist_sni("VK.COM."))
        self.assertFalse(sr.is_ru_whitelist_sni("example.com"))

    def test_reality_link_traits(self):
        t = sr.inspect_link_for_russia(RU_LINK)
        self.assertTrue(t["is_reality"])
        self.assertTrue(t["has_ru_sni"])
        self.assertTrue(t["is_russia_ready"])

    def test_xhttp_hy2_ss2022_traits(self):
        for link, key in ((XHTTP_LINK, "is_xhttp"), (HY2_LINK, "is_hy2_tuic"),
                          (SS2022_LINK, "is_ss2022")):
            with self.subTest(link=link):
                t = sr.inspect_link_for_russia(link)
                self.assertTrue(t[key])
                self.assertTrue(t["is_russia_ready"])

    def test_plain_vmess_is_not_russia_ready(self):
        vmess = ("vmess://eyJ2IjoiMiIsInBzIjoib3BsYWluIiwiYWRkIjoiMS4yLjMuNCIsInBvcnQiOiI0NDMifQ==")
        self.assertFalse(sr.inspect_link_for_russia(vmess)["is_russia_ready"])
        self.assertFalse(sr.inspect_link_for_russia(PLAIN_LINK)["is_russia_ready"])


class ScoringTests(unittest.TestCase):
    def test_small_feed_with_ru_sni_is_admitted_full(self):
        body = "\n".join(feed(RU_LINK, 5) + feed(PLAIN_LINK, 5))
        with patch.object(sr, "http_get_text", return_value=(body, None)):
            res = sr.evaluate_subscription_for_russia("https://example.com/sub")
        self.assertTrue(res["ok"])
        self.assertEqual(res["links"], 10)
        self.assertEqual(res["ru_sni_count"], 5)
        self.assertGreaterEqual(res["ru_suitability_score"], 40)
        self.assertTrue(res["admitted_full"])
        self.assertFalse(res["admitted_sieve"])

    def test_plain_feed_is_rejected(self):
        body = "\n".join(feed(PLAIN_LINK, 20))
        with patch.object(sr, "http_get_text", return_value=(body, None)):
            res = sr.evaluate_subscription_for_russia("https://example.com/plain")
        self.assertFalse(res["admitted_full"])
        self.assertFalse(res["admitted_sieve"])
        self.assertEqual(res["ru_suitability_score"], 0)

    def test_oversized_feed_is_sieved_not_discarded(self):
        body = "\n".join(feed(RU_LINK, 20) + feed(PLAIN_LINK, 880))
        with patch.object(sr, "http_get_text", return_value=(body, None)):
            res = sr.evaluate_subscription_for_russia("https://example.com/huge")
        self.assertEqual(res["links"], 900)
        self.assertFalse(res["admitted_full"])
        self.assertTrue(res["admitted_sieve"])
        self.assertGreaterEqual(len(res["sieved_links"]), 10)
        self.assertTrue(all("sni=vk.com" in l for l in res["sieved_links"]))

    def test_fetch_error_is_reported(self):
        with patch.object(sr, "http_get_text", return_value=(None, "HTTP_403")):
            res = sr.evaluate_subscription_for_russia("https://example.com/dead")
        self.assertFalse(res["ok"])
        self.assertEqual(res["links"], 0)

    def test_probe_keeps_legacy_keys(self):
        body = "\n".join(feed(RU_LINK, 6) + feed(PLAIN_LINK, 4))
        with patch.object(sr, "http_get_text", return_value=(body, None)):
            res = sr.probe("https://example.com/sub")
        self.assertEqual(res["ru"], 6)
        self.assertIn("error", res)
        self.assertIn("seconds", res)


class WriterAndRegistryTests(unittest.TestCase):
    def test_atomic_write_lines_and_read_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "list.txt")
            sr.atomic_write_lines(path, ["  https://a.example/sub  ", "", "# ignored"], "header")
            self.assertEqual(sr.read_urls(path), ["https://a.example/sub"])
            self.assertIn("# header", Path(path).read_text(encoding="utf-8"))
            self.assertFalse(list(Path(tmp).glob(".*tmp*")))

    def test_atomic_write_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "report.json")
            sr.atomic_write_text(path, '{"ok": true}\n')
            text = Path(path).read_text(encoding="utf-8")
            self.assertIn('"ok"', text)
            self.assertFalse(list(Path(tmp).glob(".*tmp*")))

    def test_curated_registry_contains_expected_tiers(self):
        urls = sr.curated_urls(deep=True)
        self.assertGreaterEqual(len(sr.curated_urls()), 25)
        self.assertIn("https://gitverse.ru/api/repos/272/wl/raw/branch/master/whitelist", urls)
        self.assertTrue(any("rjsxrd" in u for u in urls))
        self.assertGreater(len(urls), len(sr.curated_urls()))


class PipelineHelperTests(unittest.TestCase):
    def test_semantic_dedup_ignores_remark(self):
        a = "vless://u@1.2.3.4:443?sni=vk.com#A"
        b = "vless://u@1.2.3.4:443?sni=vk.com#B"
        self.assertEqual(run.link_identity(a), run.link_identity(b))
        self.assertEqual(len(run.uniq([a, b])), 1)

    def test_semantic_dedup_keeps_different_endpoints(self):
        a = "vless://u@1.2.3.4:443?sni=vk.com#A"
        b = "vless://u@9.9.9.9:443?sni=vk.com#A"
        self.assertEqual(len(run.uniq([a, b])), 2)

    def test_xray_config_uses_no_removed_allowinsecure(self):
        import retest
        link = ("vless://u@1.2.3.4:443?type=xhttp&security=tls&"
                "sni=vk.com&allowInsecure=1#X")
        ob = retest.xray_out(link, 'o0')
        self.assertIsNotNone(ob)
        self.assertNotIn('allowInsecure', ob['streamSettings']['tlsSettings'])


if __name__ == "__main__":
    unittest.main()
