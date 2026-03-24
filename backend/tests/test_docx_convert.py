import unittest

import fitz

from docx_convert import docx_bytes_to_pdf_bytes, pdf_bytes_to_docx_bytes, pdf_filename_to_docx_name


class TestDocxConvert(unittest.TestCase):
    def test_pdf_filename_to_docx_name(self) -> None:
        self.assertEqual(pdf_filename_to_docx_name("report.pdf"), "report.docx")
        self.assertEqual(pdf_filename_to_docx_name("noext"), "noext.docx")

    def test_pdf_to_docx_non_empty(self) -> None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Hello")
        pdf_bytes = doc.tobytes()
        doc.close()
        docx_bytes = pdf_bytes_to_docx_bytes(pdf_bytes)
        self.assertGreater(len(docx_bytes), 100)
        self.assertTrue(docx_bytes.startswith(b"PK"))

    def test_docx_round_trip_pdf(self) -> None:
        """Requires Microsoft Word (docx2pdf) or LibreOffice for DOCX→PDF."""
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Round trip")
        pdf_bytes = doc.tobytes()
        doc.close()
        docx_bytes = pdf_bytes_to_docx_bytes(pdf_bytes)
        try:
            out_pdf = docx_bytes_to_pdf_bytes(docx_bytes)
        except RuntimeError as e:
            self.skipTest(f"DOCX→PDF not available in this environment: {e}")
        self.assertGreater(len(out_pdf), 100)
        self.assertTrue(out_pdf.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
