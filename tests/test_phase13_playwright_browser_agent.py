"""Automated test suite for Phase 13: Playwright Browser Agent & Form Navigator."""

from __future__ import annotations
import shutil
import tempfile
import unittest
from pathlib import Path

import sys
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from browser_agent.session_manager import BrowserSessionManager
from browser_agent.form_navigator import FormNavigator
from browser_agent.playwright_executor import PlaywrightFormExecutor, BrowserSubmissionResult


class TestPhase13PlaywrightBrowserAgent(unittest.TestCase):
    """Verifies headless browser session configuration, semantic DOM form analysis, and safety gates."""

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.session_mgr = BrowserSessionManager(session_dir=self.temp_dir)
        self.executor = PlaywrightFormExecutor(session_manager=self.session_mgr)
        self.navigator = FormNavigator()

        # Create dummy resume file for attachment tests
        self.dummy_resume = self.temp_dir / "sample_resume.pdf"
        self.dummy_resume.write_text("Dummy resume PDF binary content", encoding="utf-8")

        self.candidate_data = {
            "first_name": "Elena",
            "last_name": "Rostova",
            "full_name": "Elena Rostova",
            "email": "elena.rostova@example.com",
            "phone": "+1-555-0199",
            "linkedin_url": "https://linkedin.com/in/elena-rostova",
            "github_url": "https://github.com/elena-rostova",
            "portfolio_url": "https://elena-rostova.dev",
            "resume_pdf_path": str(self.dummy_resume)
        }

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_1_form_navigator_field_extraction_and_mapping(self):
        """1. FormNavigator identifies form inputs and maps candidate profile data."""
        sample_html = """
        <form>
            <label for="fname">First Name</label>
            <input type="text" id="fname" name="first_name" required>
            
            <label for="lname">Last Name</label>
            <input type="text" id="lname" name="last_name" required>
            
            <label for="user_email">Email Address</label>
            <input type="email" id="user_email" name="email">
            
            <label for="user_phone">Mobile Number</label>
            <input type="tel" id="user_phone" name="phone">
            
            <label for="cv_file">Upload Resume / CV</label>
            <input type="file" id="cv_file" name="resume">
            
            <label for="li_url">LinkedIn URL</label>
            <input type="url" id="li_url" name="linkedin">
        </form>
        """

        parsed = self.navigator.parse_form_html(sample_html)
        self.assertFalse(parsed["has_captcha"])
        self.assertEqual(len(parsed["fields"]), 6)

        mapped = self.navigator.map_candidate_data(parsed["fields"], self.candidate_data)
        self.assertEqual(mapped.get("first_name"), "Elena")
        self.assertEqual(mapped.get("last_name"), "Rostova")
        self.assertEqual(mapped.get("email"), "elena.rostova@example.com")
        self.assertEqual(mapped.get("phone"), "+1-555-0199")
        self.assertEqual(mapped.get("resume"), str(self.dummy_resume))
        self.assertEqual(mapped.get("linkedin"), "https://linkedin.com/in/elena-rostova")

    def test_2_form_navigator_captcha_detection(self):
        """2. FormNavigator accurately detects anti-bot and CAPTCHA challenge markers."""
        recaptcha_html = '<div><div class="g-recaptcha" data-sitekey="xyz"></div></div>'
        res1 = self.navigator.parse_form_html(recaptcha_html)
        self.assertTrue(res1["has_captcha"])
        self.assertEqual(res1["captcha_type"], "reCAPTCHA")

        hcaptcha_html = '<iframe src="https://hcaptcha.com/check"></iframe>'
        res2 = self.navigator.parse_form_html(hcaptcha_html)
        self.assertTrue(res2["has_captcha"])
        self.assertEqual(res2["captcha_type"], "hCaptcha")

        turnstile_html = '<div id="turnstile" class="cf-turnstile"></div>'
        res3 = self.navigator.parse_form_html(turnstile_html)
        self.assertTrue(res3["has_captcha"])
        self.assertEqual(res3["captcha_type"], "Cloudflare Turnstile")

    def test_3_form_navigator_sensitive_question_detection(self):
        """3. FormNavigator intercepts visa sponsorship and desired salary declarations."""
        sensitive_html = """
        <form>
            <label for="salary">What is your desired base annual salary in USD?</label>
            <input type="text" id="salary" name="desired_salary">
            
            <label for="visa">Will you now or in the future require visa sponsorship?</label>
            <select id="visa" name="visa_sponsorship">
                <option value="yes">Yes</option>
                <option value="no">No</option>
            </select>
        </form>
        """

        parsed = self.navigator.parse_form_html(sensitive_html)
        self.assertEqual(len(parsed["sensitive_questions"]), 2)
        categories = {q["category"] for q in parsed["sensitive_questions"]}
        self.assertIn("desired_salary", categories)
        self.assertIn("visa_sponsorship", categories)

    def test_4_playwright_executor_dry_run_safety(self):
        """4. PlaywrightFormExecutor fills form safely in dry-run mode and avoids submission."""
        standard_html = """
        <form>
            <input type="text" name="first_name">
            <input type="text" name="last_name">
            <input type="email" name="email">
            <input type="file" name="resume">
        </form>
        """

        res = self.executor.execute_form_flow(
            application_url="https://boards.greenhouse.io/remote-job/apply",
            candidate_data=self.candidate_data,
            html_markup=standard_html,
            is_dry_run=True,
            auto_apply_enabled=False
        )

        self.assertEqual(res.status, "DRY_RUN_COMPLETED")
        self.assertTrue(res.is_dry_run)
        self.assertEqual(len(res.mapped_fields), 4)
        self.assertIsNotNone(res.screenshot_path)
        self.assertTrue(Path(res.screenshot_path).exists())

    def test_5_playwright_executor_captcha_halt(self):
        """5. PlaywrightFormExecutor halts automation when CAPTCHA is detected."""
        captcha_html = """
        <form>
            <input type="text" name="first_name">
            <div class="h-captcha"></div>
        </form>
        """

        res = self.executor.execute_form_flow(
            application_url="https://jobs.lever.co/target-company/apply",
            candidate_data=self.candidate_data,
            html_markup=captcha_html,
            is_dry_run=True
        )

        self.assertEqual(res.status, "PAUSED_USER_INPUT_REQUIRED")
        self.assertIn("Anti-Bot / CAPTCHA Challenge detected", res.paused_reason)
        self.assertIsNotNone(res.screenshot_path)
        self.assertTrue(Path(res.screenshot_path).exists())

    def test_6_playwright_executor_sensitive_question_halt(self):
        """6. PlaywrightFormExecutor halts automation when sensitive questions are encountered."""
        sensitive_html = """
        <form>
            <label for="work_auth">Do you require work authorization or visa sponsorship?</label>
            <input type="text" id="work_auth" name="work_auth">
        </form>
        """

        res = self.executor.execute_form_flow(
            application_url="https://jobs.ashbyhq.com/company/apply",
            candidate_data=self.candidate_data,
            html_markup=sensitive_html,
            is_dry_run=True
        )

        self.assertEqual(res.status, "PAUSED_USER_INPUT_REQUIRED")
        self.assertIn("Sensitive question detected", res.paused_reason)
        self.assertIsNotNone(res.screenshot_path)
        self.assertTrue(Path(res.screenshot_path).exists())

    def test_7_browser_session_manager_options(self):
        """7. BrowserSessionManager generates stealth context options and handles cleanup."""
        opts = self.session_mgr.get_context_options(user_id="usr-456")
        self.assertEqual(opts["viewport"]["width"], 1280)
        self.assertEqual(opts["viewport"]["height"], 800)
        self.assertIn("Chrome", opts["user_agent"])
        self.assertTrue(opts["ignore_https_errors"])

        # Test cleanup
        cleaned = self.session_mgr.cleanup_old_sessions()
        self.assertIsInstance(cleaned, int)


if __name__ == "__main__":
    unittest.main()
