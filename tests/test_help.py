"""In-plugin help and the user guide stay in step with the tool list."""

import ast
import os
import re
import unittest

from tests import _path  # noqa: F401
from vector_forge.core import help_text

ROOT = _path.ROOT
DOCS = os.path.join(ROOT, "docs")


def sidebar_keys():
    """Page keys of ``SECTIONS`` in ui/main_dialog.py, read without importing Qt."""
    src = open(os.path.join(ROOT, "vector_forge", "ui", "main_dialog.py"), encoding="utf-8")
    with src:
        tree = ast.parse(src.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", "") == "SECTIONS" for t in node.targets):
            sections = ast.literal_eval(node.value)
            return [item[0] for _title, items in sections for item in items]
    raise AssertionError("SECTIONS not found")


class HelpTextTests(unittest.TestCase):
    def test_every_tool_has_help_and_a_guide_page(self):
        keys = sidebar_keys()
        self.assertEqual(set(keys), set(help_text.HELP))
        self.assertEqual(set(keys), set(help_text.TOOL_DOCS))
        for key in keys:
            path = os.path.join(DOCS, "tools", help_text.TOOL_DOCS[key] + ".md")
            self.assertTrue(os.path.isfile(path), f"missing guide page {path}")

    def test_help_html(self):
        html = help_text.help_html("health")
        self.assertIn("<ol", html)
        self.assertIn("Scan", html)
        self.assertIn("docs/tools/health-check.md", html)
        self.assertEqual(help_text.help_html("nope"), "")

    def test_urls(self):
        self.assertTrue(help_text.doc_url("sql").endswith("docs/tools/sql.md"))
        self.assertTrue(help_text.doc_url(None).endswith("docs/README.md"))
        self.assertTrue(help_text.guide_url("faq").endswith("docs/faq.md"))
        for page in ("getting-started", "faq", "README"):
            self.assertTrue(os.path.isfile(os.path.join(DOCS, page + ".md")), page)


class DocsLinkTests(unittest.TestCase):
    def test_relative_links_resolve(self):
        link = re.compile(r"\]\(([^)#\s]+\.md)(#[^)]*)?\)")
        broken = []
        pages = [os.path.join(ROOT, "README.md")]
        for folder, _dirs, files in os.walk(DOCS):
            pages += [os.path.join(folder, n) for n in files if n.endswith(".md")]
        for path in pages:
            folder = os.path.dirname(path)
            with open(path, encoding="utf-8") as fh:
                for target, _anchor in link.findall(fh.read()):
                    if "://" in target:
                        continue
                    if not os.path.isfile(os.path.normpath(os.path.join(folder, target))):
                        broken.append(f"{os.path.relpath(path, ROOT)} → {target}")
        self.assertEqual(broken, [])


if __name__ == "__main__":
    unittest.main()
