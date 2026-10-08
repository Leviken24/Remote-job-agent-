"""Phase 23 Tests: Autonomous Multi-Tenant Organization, Team Permissions & RBAC."""

import unittest
import uuid
from fastapi.testclient import TestClient
from fastapi import HTTPException

from database.connection import get_db, init_db
from database.models import User, Organization, CoachAssignment, UserProfile, UserJobMatch, Application
from backend.main import app
from backend.auth_deps import get_current_user
from backend.rbac import (
    ROLE_USER,
    ROLE_COACH,
    ROLE_ADMIN,
    require_roles,
    can_access_candidate,
    assert_candidate_access,
)


class TestPhase23RBACAndMultiTenancy(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.client = TestClient(app)
        self.suffix = uuid.uuid4().hex[:6]
        self.candidate_id = f"candidate_{self.suffix}"
        self.coach_id = f"coach_{self.suffix}"
        self.admin_id = f"admin_{self.suffix}"
        self.other_coach_id = f"other_coach_{self.suffix}"

        with get_db() as session:
            candidate = User(
                id=self.candidate_id,
                email=f"candidate_{self.suffix}@test.com",
                name="Candidate Alpha",
                password_hash="hash123",
                role=ROLE_USER,
                is_active=True
            )
            coach = User(
                id=self.coach_id,
                email=f"coach_{self.suffix}@test.com",
                name="Coach Beta",
                password_hash="hash123",
                role=ROLE_COACH,
                is_active=True
            )
            admin = User(
                id=self.admin_id,
                email=f"admin_{self.suffix}@test.com",
                name="Admin Gamma",
                password_hash="hash123",
                role=ROLE_ADMIN,
                is_active=True
            )
            other_coach = User(
                id=self.other_coach_id,
                email=f"other_{self.suffix}@test.com",
                name="Coach Delta",
                password_hash="hash123",
                role=ROLE_COACH,
                is_active=True
            )

            session.add_all([candidate, coach, admin, other_coach])
            session.commit()

    def tearDown(self):
        app.dependency_overrides.clear()
        with get_db() as session:
            session.query(CoachAssignment).filter(
                CoachAssignment.coach_id.in_([self.coach_id, self.other_coach_id])
            ).delete(synchronize_session=False)
            session.query(User).filter(
                User.id.in_([self.candidate_id, self.coach_id, self.admin_id, self.other_coach_id])
            ).delete(synchronize_session=False)
            session.commit()

    def _make_mock_user(self, user_id: str, role: str, org_id: str = None):
        class MockUser:
            pass
        u = MockUser()
        u.id = user_id
        u.email = f"{user_id}@test.com"
        u.name = f"Mock {user_id}"
        u.role = role
        u.org_id = org_id
        u.is_active = True
        return u

    def test_require_roles_dependency(self):
        """Test require_roles enforcer raises 403 for unauthorized roles."""
        checker_admin_only = require_roles(ROLE_ADMIN)
        admin_user = self._make_mock_user(self.admin_id, ROLE_ADMIN)
        candidate_user = self._make_mock_user(self.candidate_id, ROLE_USER)
        coach_user = self._make_mock_user(self.coach_id, ROLE_COACH)

        # Admin user allowed
        verified_admin = checker_admin_only(current_user=admin_user)
        self.assertEqual(verified_admin.id, self.admin_id)

        # Candidate rejected
        with self.assertRaises(HTTPException) as ctx:
            checker_admin_only(current_user=candidate_user)
        self.assertEqual(ctx.exception.status_code, 403)

        # Coach rejected from admin-only
        with self.assertRaises(HTTPException) as ctx:
            checker_admin_only(current_user=coach_user)
        self.assertEqual(ctx.exception.status_code, 403)

        # Coach allowed on coach_or_admin
        checker_coach_admin = require_roles(ROLE_COACH, ROLE_ADMIN)
        verified_coach = checker_coach_admin(current_user=coach_user)
        self.assertEqual(verified_coach.id, self.coach_id)

    def test_candidate_access_scoping_rules(self):
        """Test candidate access hierarchy: self, admin, assigned coach, org match."""
        cand_user = self._make_mock_user(self.candidate_id, ROLE_USER)
        admin_user = self._make_mock_user(self.admin_id, ROLE_ADMIN)
        coach_user = self._make_mock_user(self.coach_id, ROLE_COACH)

        with get_db() as session:
            # 1. Candidate accessing self
            self.assertTrue(can_access_candidate(cand_user, self.candidate_id, session))

            # 2. Admin accessing candidate
            self.assertTrue(can_access_candidate(admin_user, self.candidate_id, session))

            # 3. Unassigned coach accessing candidate -> False
            self.assertFalse(can_access_candidate(coach_user, self.candidate_id, session))
            with self.assertRaises(HTTPException):
                assert_candidate_access(coach_user, self.candidate_id, session)

            # 4. Assign coach
            assignment = CoachAssignment(
                coach_id=self.coach_id,
                candidate_id=self.candidate_id,
                notes="Assigned for interview coaching"
            )
            session.add(assignment)
            session.commit()

            # Now assigned coach has access
            self.assertTrue(can_access_candidate(coach_user, self.candidate_id, session))

    def test_organization_membership_access(self):
        """Test that coach within the same organization can access candidate data."""
        org_id = f"org_{self.suffix}"
        with get_db() as session:
            cand = session.query(User).filter_by(id=self.candidate_id).first()
            cand.org_id = org_id
            c_coach = session.query(User).filter_by(id=self.other_coach_id).first()
            c_coach.org_id = org_id
            session.commit()

            coach_user = self._make_mock_user(self.other_coach_id, ROLE_COACH, org_id=org_id)
            self.assertTrue(can_access_candidate(coach_user, self.candidate_id, session))

    def test_admin_update_user_role_endpoint(self):
        """Test PUT /api/admin/users/{user_id}/role by Admin, and rejected for Candidate."""
        cand_user = self._make_mock_user(self.candidate_id, ROLE_USER)
        admin_user = self._make_mock_user(self.admin_id, ROLE_ADMIN)

        # 1. Candidate attempting role elevation -> 403 Forbidden
        app.dependency_overrides[get_current_user] = lambda: cand_user
        resp = self.client.put(
            f"/api/admin/users/{self.candidate_id}/role",
            json={"role": "admin"}
        )
        self.assertEqual(resp.status_code, 403)

        # 2. Admin elevating candidate -> 200 OK
        app.dependency_overrides[get_current_user] = lambda: admin_user
        resp = self.client.put(
            f"/api/admin/users/{self.candidate_id}/role",
            json={"role": "coach"}
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["new_role"], "coach")

        # 3. Admin attempting invalid role -> 400 Bad Request
        resp_invalid = self.client.put(
            f"/api/admin/users/{self.candidate_id}/role",
            json={"role": "superuser"}
        )
        self.assertEqual(resp_invalid.status_code, 400)

    def test_organization_and_coach_assignment_endpoints(self):
        """Test organization creation and coach assignment endpoints."""
        admin_user = self._make_mock_user(self.admin_id, ROLE_ADMIN)
        coach_user = self._make_mock_user(self.coach_id, ROLE_COACH)
        app.dependency_overrides[get_current_user] = lambda: admin_user

        # Create organization
        org_slug = f"tech-co-{self.suffix}"
        resp_org = self.client.post(
            "/api/admin/organizations",
            json={"name": "Tech Co", "slug": org_slug, "tier": "enterprise"}
        )
        self.assertEqual(resp_org.status_code, 200)
        org_data = resp_org.json()
        self.assertEqual(org_data["slug"], org_slug)

        # Assign coach to candidate
        resp_assign = self.client.post(
            "/api/admin/coach-assignments",
            json={
                "coach_id": self.coach_id,
                "candidate_id": self.candidate_id,
                "notes": "Remote career acceleration"
            }
        )
        self.assertEqual(resp_assign.status_code, 200)
        assign_data = resp_assign.json()
        self.assertEqual(assign_data["coach_id"], self.coach_id)
        self.assertEqual(assign_data["candidate_id"], self.candidate_id)

        # Coach accesses candidate overview
        app.dependency_overrides[get_current_user] = lambda: coach_user
        resp_overview = self.client.get(f"/api/admin/candidates/{self.candidate_id}/overview")
        self.assertEqual(resp_overview.status_code, 200)
        overview = resp_overview.json()
        self.assertEqual(overview["candidate_id"], self.candidate_id)


if __name__ == "__main__":
    unittest.main()
