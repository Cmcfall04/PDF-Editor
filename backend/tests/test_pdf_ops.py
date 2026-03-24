import unittest

import fitz

from pdf_ops import document_to_bytes, replace_text


class TestPdfOps(unittest.TestCase):
    def test_replace_all(self) -> None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Hello World")
        count, err = replace_text(doc, "Hello", "Hi", replace_all=True)
        self.assertIsNone(err)
        self.assertEqual(count, 1)
        out = fitz.open(stream=document_to_bytes(doc), filetype="pdf")
        self.assertIn("Hi", out[0].get_text())
        out.close()
        doc.close()

    def test_replace_first_only(self) -> None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "foo foo")
        count, err = replace_text(doc, "foo", "x", replace_all=False)
        self.assertIsNone(err)
        self.assertEqual(count, 1)
        out = fitz.open(stream=document_to_bytes(doc), filetype="pdf")
        text = out[0].get_text()
        self.assertIn("x", text)
        out.close()
        doc.close()

    def test_not_found(self) -> None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "abc")
        count, err = replace_text(doc, "missing", "x", replace_all=True)
        self.assertIsNotNone(err)
        self.assertEqual(count, 0)
        doc.close()

    def test_replacement_matches_span_font_size(self) -> None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Zoom", fontsize=18, fontname="helv")
        count, err = replace_text(doc, "Zoom", "Big", replace_all=True)
        self.assertIsNone(err)
        self.assertEqual(count, 1)
        out = fitz.open(stream=document_to_bytes(doc), filetype="pdf")
        p = out[0]
        sizes = []
        for block in p.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    if "Big" in (span.get("text") or ""):
                        sizes.append(span["size"])
        self.assertTrue(sizes, "replacement text should appear in text layer")
        self.assertAlmostEqual(sizes[0], 18.0, places=1)
        out.close()
        doc.close()


if __name__ == "__main__":
    unittest.main()
