import unittest
from unittest.mock import patch

from kicad_agent.evidence import html_to_text, validate_public_url


class EvidenceTests(unittest.TestCase):
    def test_html_is_reduced_to_text(self):
        self.assertEqual(html_to_text("<p>A &amp; B</p><script>bad()</script>"), "A & B")

    @patch("kicad_agent.evidence.socket.getaddrinfo")
    def test_private_hosts_are_blocked(self, lookup):
        lookup.return_value = [(2, 1, 6, "", ("127.0.0.1", 443))]
        with self.assertRaises(ValueError):
            validate_public_url("https://example.test/circuit")

    def test_non_https_is_blocked(self):
        with self.assertRaises(ValueError):
            validate_public_url("http://example.com")


if __name__ == "__main__":
    unittest.main()
