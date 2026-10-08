"""Unit tests for Master Profile validation and serialization."""

import unittest
from pathlib import Path
import tempfile
import json

from resume_engine.master_profile import (
    MasterProfileData,
    MasterProfileManager,
    SkillsCollection,
    EducationItem,
    WorkExperienceItem,
    ProjectItem,
)


class TestMasterProfile(unittest.TestCase):
    def test_schema_validation(self):
        profile = MasterProfileData(
            full_name="Alex Mercer",
            email="alex@domain.com",
            phone="+1-555-0199",
            summary="Cybersecurity & Python Backend Engineer",
            skills=SkillsCollection(
                programming_languages=["Python", "Go", "SQL"],
                frameworks_and_libraries=["FastAPI", "Flask"],
                cloud_technologies=["AWS", "Docker"],
                cybersecurity_knowledge=["OWASP", "OAuth2", "Network Security"]
            ),
            education=[
                EducationItem(
                    institution="State University",
                    degree="B.S. Computer Science",
                    graduation_year=2024
                )
            ],
            work_experience=[
                WorkExperienceItem(
                    company="TechCorp",
                    role="Software Engineer Intern",
                    is_remote=True,
                    start_date="2023-05",
                    end_date="2023-12",
                    bullet_points=["Built REST APIs using FastAPI and PostgreSQL"]
                )
            ]
        )

        all_skills = profile.skills.all_skills()
        self.assertIn("Python", all_skills)
        self.assertIn("FastAPI", all_skills)
        self.assertIn("OWASP", all_skills)
        self.assertEqual(len(profile.work_experience), 1)
        self.assertTrue(profile.work_experience[0].is_remote)

    def test_save_and_load_manager(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "profile.json"
            manager = MasterProfileManager(profile_path=file_path)

            profile = manager.get_or_create_default(full_name="Jane Doe", email="jane@example.com")
            self.assertEqual(profile.full_name, "Jane Doe")
            self.assertTrue(file_path.exists())

            # Reload
            manager2 = MasterProfileManager(profile_path=file_path)
            loaded = manager2.load()
            self.assertEqual(loaded.email, "jane@example.com")


if __name__ == "__main__":
    unittest.main()
