"""Global Canonical Jobs API router."""

from __future__ import annotations
from typing import Optional, List
from fastapi import APIRouter, HTTPException, Query, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Job as JobModel, User
from backend.auth_deps import get_current_user

router = APIRouter(prefix="/api/jobs", tags=["Global Jobs"])


@router.get("/")
def list_global_jobs(
    remote_only: bool = Query(True),
    category: Optional[str] = Query(None),
    company: Optional[str] = Query(None),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
    current_user: User = Depends(get_current_user)
):
    """Retrieve global canonical jobs (isolated from test fixtures)."""
    with get_db() as session:
        query = session.query(JobModel).filter_by(is_test_data=False)

        if remote_only:
            query = query.filter(JobModel.remote_status.in_([
                "FULLY_REMOTE", "REMOTE_INTERNSHIP", "REMOTE_PART_TIME", "REMOTE_CONTRACT", "REMOTE_CANDIDATE"
            ]))

        if company:
            query = query.filter(JobModel.company.ilike(f"%{company}%"))

        if category:
            query = query.filter(JobModel.role.ilike(f"%{category}%"))

        jobs = query.order_by(JobModel.date_found.desc()).offset(offset).limit(limit).all()

        return [
            {
                "job_id": j.job_id,
                "company": j.company,
                "role": j.role,
                "source": j.source,
                "job_url": j.job_url,
                "application_url": j.application_url,
                "remote_status": j.remote_status,
                "remote_confidence": j.remote_confidence,
                "geographic_restriction": j.geographic_restriction,
                "legitimacy_status": j.legitimacy_status,
                "date_found": j.date_found.isoformat() if j.date_found else None,
                "description_preview": j.description[:300] + "..."
            }
            for j in jobs
        ]


@router.get("/{job_id}")
def get_job_detail(
    job_id: str,
    current_user: User = Depends(get_current_user)
):
    """Get complete details for a single canonical job."""
    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=job_id, is_test_data=False).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        return {
            "job_id": job.job_id,
            "company": job.company,
            "role": job.role,
            "source": job.source,
            "job_url": job.job_url,
            "application_url": job.application_url,
            "remote_status": job.remote_status,
            "remote_confidence": job.remote_confidence,
            "geographic_restriction": job.geographic_restriction,
            "legitimacy_status": job.legitimacy_status,
            "legitimacy_confidence": job.legitimacy_confidence,
            "description": job.description,
            "date_found": job.date_found.isoformat() if job.date_found else None,
            "date_posted": job.date_posted
        }


@router.get("/{job_id}/salary-insights")
def get_job_salary_insights(
    job_id: str,
    current_user: User = Depends(get_current_user)
):
    """Analyze salary disclosures and calculate market benchmarks for a job posting."""
    from job_analyzer.salary_engine import SalaryEngine

    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        engine = SalaryEngine()
        res = engine.benchmark_salary(
            job_description=job.description,
            domain="Software Engineering",
            seniority="Mid-Level"
        )
        return res.to_dict()


@router.get("/{job_id}/company-radar")
def get_job_company_radar(
    job_id: str,
    current_user: User = Depends(get_current_user)
):
    """Evaluate company culture, burnout risk indicators, and financial stability."""
    from job_analyzer.company_radar import CompanyRadarAnalyzer

    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        analyzer = CompanyRadarAnalyzer()
        res = analyzer.analyze_company_signals(
            company=job.company,
            job_description=job.description
        )
        return res.to_dict()


