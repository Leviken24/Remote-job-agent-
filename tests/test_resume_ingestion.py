"""Tests for Resume PDF/DOC/DOCX parsing, hashing, text extraction, and ingestion."""

import unittest
import tempfile
import os
from pathlib import Path
from docx import Document
from reportlab.pdfgen import canvas

from resume_engine.parser import parse_and_store_resume, calculate_file_hash
from resume_engine.extractor import extract_structured_resume_data, classify_skills
from resume_engine.ingest import ingest_resume
from config.settings import settings


class TestResumeIngestion(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.storage_dir = self.tmp_path / "storage"

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _create_sample_pdf(self, path: Path) -> None:
        """Create a sample resume PDF using reportlab."""
        c = canvas.Canvas(str(path))
        c.drawString(50, 800, "John Developer")
        c.drawString(50, 780, "john.dev@example.com | +1-234-567-8900 | github.com/johndev")
        c.drawString(50, 750, "SUMMARY")
        c.drawString(50, 735, "Full-Stack and Cloud Software Engineer with Python and AWS experience.")
        c.drawString(50, 705, "TECHNICAL SKILLS")
        c.drawString(50, 690, "Languages: Python, TypeScript, SQL, Bash")
        c.drawString(50, 675, "Frameworks: FastAPI, React, Node.js, Flask")
        c.drawString(50, 660, "Cloud & DevOps: AWS, Docker, Kubernetes, GitHub Actions")
        c.drawString(50, 645, "Security: OWASP, OAuth2, JWT, Penetration Testing")
        c.drawString(50, 615, "EDUCATION")
        c.drawString(50, 600, "Bachelor of Technology in Computer Science, State Tech University, 2024")
        c.save()

    def _create_sample_docx(self, path: Path) -> None:
        """Create a sample resume DOCX using python-docx."""
        doc = Document()
        doc.add_heading("Jane Engineer", level=1)
        doc.add_paragraph("jane.engineer@remotejob.org | +1-987-654-3210 | github.com/janeengineer")
        
        doc.add_heading("Summary", level=2)
        doc.add_paragraph("AI and Machine Learning Engineer specializing in Python, PyTorch, LangChain, and Ollama.")
        
        doc.add_heading("Technical Skills", level=2)
        doc.add_paragraph("Python, Go, PostgreSQL, Redis, Docker, LangChain, Ollama, Machine Learning, PyTorch")
        
        doc.add_heading("Experience", level=2)
        p = doc.add_paragraph("AI Engineer Intern - NextGen Startups")
        doc.add_paragraph("Built automated RAG retrieval pipelines using LangChain and FastAPI.")
        
        doc.add_heading("Education", level=2)
        doc.add_paragraph("Master of Science in Artificial Intelligence, Institute of Technology, 2025")
        doc.save(str(path))

    def test_pdf_parsing_and_integrity(self):
        pdf_file = self.tmp_path / "resume_john.pdf"
        self._create_sample_pdf(pdf_file)

        original_hash = calculate_file_hash(pdf_file)
        parsed = parse_and_store_resume(pdf_file, self.storage_dir)

        self.assertEqual(parsed.file_hash, original_hash)
        self.assertEqual(parsed.file_format, "pdf")
        self.assertIn("John Developer", parsed.raw_text)
        self.assertIn("john.dev@example.com", parsed.raw_text)

        # Confirm stored copy exists and matches exact original hash
        stored_path = Path(parsed.stored_path)
        self.assertTrue(stored_path.exists())
        self.assertEqual(calculate_file_hash(stored_path), original_hash)

    def test_docx_parsing_and_integrity(self):
        docx_file = self.tmp_path / "resume_jane.docx"
        self._create_sample_docx(docx_file)

        original_hash = calculate_file_hash(docx_file)
        parsed = parse_and_store_resume(docx_file, self.storage_dir)

        self.assertEqual(parsed.file_hash, original_hash)
        self.assertEqual(parsed.file_format, "docx")
        self.assertIn("Jane Engineer", parsed.raw_text)
        self.assertIn("jane.engineer@remotejob.org", parsed.raw_text)

    def test_skill_taxonomy_classification(self):
        sample_text = """
        Proficient in Python, TypeScript, and SQL.
        Experience building backend systems with FastAPI, Flask, and React.
        Deployed microservices to AWS with Docker and GitHub Actions.
        Knowledge of OWASP, OAuth2, and basic Penetration Testing.
        Trained Machine Learning models with PyTorch and LangChain.
        """
        classified = classify_skills(sample_text)
        self.assertIn("Python", classified["programming_languages"])
        self.assertIn("Fastapi", [s.capitalize() for s in classified["frameworks_and_libraries"]])
        self.assertIn("AWS", classified["cloud_technologies"])
        self.assertIn("Docker", classified["cloud_technologies"])
        self.assertIn("OWASP", classified["cybersecurity_knowledge"])
        self.assertIn("Pytorch", [s.capitalize() for s in classified["ai_and_ml"]])

    def test_end_to_end_ingestion(self):
        pdf_file = self.tmp_path / "e2e_resume.pdf"
        self._create_sample_pdf(pdf_file)

        profile = ingest_resume(pdf_file, override_email="e2e_user@example.com")
        self.assertEqual(profile.email, "e2e_user@example.com")
        self.assertTrue(len(profile.skills.all_skills()) > 0)


if __name__ == "__main__":
    unittest.main()
