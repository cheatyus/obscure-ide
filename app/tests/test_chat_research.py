"""Tests are synthetic. No provider, account, files, or web access."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chat_research import (MAX_WEB_SEARCH_CALLS, ResearchError, research_payload,
                           research_report, supports_research)


def annotation(url, title="Public document", start=0, end=16):
    return {"type": "url_citation", "url": url, "title": title,
            "start_index": start, "end_index": end}


def corpus(annotations, *, calls=1, text="Um ponto factual e outro relevante.", status="completed"):
    return {"status": status, "output": [
        *[{"type": "web_search_call", "status": "completed", "action": {"type": "search"}, "id": f"ws_{i}"}
          for i in range(calls)],
        {"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": text, "annotations": annotations}
        ]}
    ]}


class ResearchTest(unittest.TestCase):
    def test_only_native_allowlisted_routes(self):
        for route in ("chatgpt-plan", "openai"):
            self.assertTrue(supports_research(route, "gpt-6.3-astra"))
            request = research_payload(route, "gpt-6.3-astra", "Uma pergunta pública.")
            self.assertEqual(request["tools"], [{"type": "web_search", "search_context_size": "medium"}])
            self.assertEqual(request["input"], [{"role": "user", "content": "Uma pergunta pública."}])
            self.assertIs(request["store"], False)
            self.assertIs(request["stream"], True)
            self.assertNotIn("background", request)
            self.assertEqual(request["tool_choice"], "required")
            if route == "chatgpt-plan":
                self.assertNotIn("max_tool_calls", request)
                self.assertNotIn("max_output_tokens", request)
            else:
                self.assertEqual(request["max_tool_calls"], MAX_WEB_SEARCH_CALLS)
        for route in ("codex-cli", "antigravity", "custom:example"):
            self.assertFalse(supports_research(route, "gpt-6.3-astra"))
            with self.assertRaises(ResearchError):
                research_payload(route, "gpt-6.3-astra", "Question")
        self.assertFalse(supports_research("chatgpt-plan", "gpt-6.3-astra-test"))
        with self.assertRaises(ResearchError):
            research_payload("chatgpt-plan", "gpt-6.3-astra", " ")

    def test_evidence_and_inline_links(self):
        report = research_report(corpus([
            annotation("https://public.example.com/facts", "First"),
            annotation("https://public.example.org/another", "Second", 17, 33),
        ]))
        self.assertTrue(report.enough_sources)
        self.assertEqual(len(report.sources), 2)
        self.assertIn("[1](https://public.example.com/facts)", report.markdown)
        self.assertIn("[2](https://public.example.org/another)", report.markdown)
        self.assertIn("Fontes citadas", report.markdown)

    def test_duplicate_pages_and_subdomains_do_not_count_as_independent(self):
        report = research_report(corpus([
            annotation("https://meta.example.com/report#page1"),
            annotation("https://meta.example.com/report#page2"),
            annotation("https://news.example.com/updates"),
        ]))
        self.assertFalse(report.enough_sources)
        self.assertEqual(len(report.sources), 2)
        self.assertTrue(report.markdown.startswith("**Pesquisa parcial.**"))

    def test_cannot_promote_text_only_to_research(self):
        with self.assertRaisesRegex(ResearchError, "confirmou busca"):
            research_report(corpus([annotation("https://public.example.com/facts")], calls=0))
        with self.assertRaisesRegex(ResearchError, "não terminou"):
            research_report(corpus([annotation("https://public.example.com/facts")], status="incomplete"))
        with self.assertRaisesRegex(ResearchError, "limite de buscas"):
            research_report(corpus([annotation("https://public.example.com/facts")], calls=MAX_WEB_SEARCH_CALLS + 1))

    def test_denies_unsafe_or_unannotated_links(self):
        report = research_report(corpus([
            annotation("https://public.example.com/one"),
            annotation("https://user:password@public.example.com/two"),
            annotation("https://127.0.0.1/three"),
            annotation("file:///local"),
            annotation("https://public.example.org/four?access_token=private"),
            annotation("https://docs.local/five"),
            annotation("https://public.example.org/six", start=16, end=600),
        ], text="Uma fonte real, [fake](https://others.example.org/never)."))
        self.assertEqual(len(report.sources), 1)
        self.assertNotIn("others.example.org", report.markdown)
        self.assertNotIn("password", report.markdown)
        self.assertNotIn("access_token", report.markdown)
        self.assertNotIn("file://", report.markdown)
        with self.assertRaisesRegex(ResearchError, "não retornou citações"):
            research_report(corpus([annotation("https://127.0.0.1/")]))


if __name__ == "__main__":
    unittest.main()
