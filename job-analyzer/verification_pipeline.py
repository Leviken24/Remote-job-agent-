"""Verification pipeline coordinator.

Orchestrates legitimacy verification, remote status classification,
and persistence of VerificationRecords into the database.
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.connection import get_db, init_db
from database.models import Job as JobModel, VerificationRecord
from job_analyzer.legitimacy_verifier import LegitimacyVerifier, LegitimacyResult
from job_analyzer.remote_classifier import RemoteClassifier, RemoteClassificationResult


class VerificationPipeline:
    """Manages mandatory legitimacy and remote verification for all discovered jobs."""

    def __init__(self, check_network: bool = True):
        self.legitimacy_verifier = LegitimacyVerifier(check_network=check_network)
        self.remote_classifier = RemoteClassifier()

    def verify_job(self, session: Session, job: JobModel) -> Dict[str, Any]:
        """Execute verification for a single job and update database records."""
        # 1. Legitimacy Verification
        legit_res: LegitimacyResult = self.legitimacy_verifier.verify_opportunity(
            company=job.company,
            job_url=job.job_url,
            application_url=job.application_url,
            description=job.description,
            source_id=job.source
        )

        # 2. Remote Classification
        remote_res: RemoteClassificationResult = self.remote_classifier.classify(
            title=job.role,
            description=job.description,
            location_raw=getattr(job, "location_raw", None)
        )

        # 3. Update Job entity fields
        job.legitimacy_status = legit_res.status
        job.legitimacy_confidence = legit_res.confidence
        job.remote_status = remote_res.status
        job.remote_confidence = remote_res.confidence
        job.geographic_restriction = remote_res.geographic_restriction

        # Consolidated gate decision
        is_fully_approved = (
            legit_res.status == "VERIFIED" and
            remote_res.is_eligible and
            remote_res.confidence >= settings.min_remote_confidence
        )

        if is_fully_approved:
            job.status = "VERIFIED"
        elif legit_res.status in ["REJECTED", "SUSPICIOUS"] or not remote_res.is_eligible:
            job.status = "REJECTED"
        else:
            job.status = "PARTIALLY_VERIFIED"

        # 4. Create and persist VerificationRecord audit trail
        combined_evidence = {
            "legitimacy_evidence": legit_res.evidence,
            "legitimacy_reasons": legit_res.reasons,
            "remote_evidence": remote_res.evidence,
            "remote_disqualifications": remote_res.disqualifying_reasons
        }

        v_record = VerificationRecord(
            job_id=job.job_id,
            source_url=job.source_url,
            company_url=f"https://{legit_res.company_domain}" if legit_res.company_domain else None,
            job_url=job.job_url,
            application_url=job.application_url,
            source_type=job.source,
            company_domain=legit_res.company_domain,
            application_domain=legit_res.application_domain,
            verification_status=legit_res.status,
            verification_confidence=legit_res.confidence,
            evidence_json=combined_evidence,
            verification_evidence_json=combined_evidence
        )
        session.add(v_record)
        session.commit()

        return {
            "job_id": job.job_id,
            "company": job.company,
            "role": job.role,
            "legitimacy_status": job.legitimacy_status,
            "legitimacy_confidence": job.legitimacy_confidence,
            "remote_status": job.remote_status,
            "remote_confidence": job.remote_confidence,
            "geographic_restriction": job.geographic_restriction,
            "final_status": job.status
        }

    def verify_all_discovered(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Verify all jobs currently in DISCOVERED or UNKNOWN status."""
        results = []
        with get_db() as session:
            jobs_to_verify = session.query(JobModel).filter(
                JobModel.status.in_(["DISCOVERED", "UNKNOWN"])
            ).limit(limit).all()

            for j in jobs_to_verify:
                res = self.verify_job(session, j)
                results.append(res)

        return results


def main():
    parser = argparse.ArgumentParser(description="Run Legitimacy and Remote Verification pipeline")
    parser.add_argument("--job-id", help="Verify specific job by ID")
    parser.add_argument("--all", action="store_true", help="Verify all pending discovered jobs")
    parser.add_argument("--limit", type=int, default=20, help="Max jobs to process")
    args = parser.parse_args()

    init_db()
    pipeline = VerificationPipeline()

    print("=== Running Legitimacy & Remote Verification Pipeline ===")
    if args.job_id:
        with get_db() as session:
            job = session.query(JobModel).filter_by(job_id=args.job_id).first()
            if not job:
                print(f"Error: Job {args.job_id} not found.")
                sys.exit(1)
            res = pipeline.verify_job(session, job)
            print(f"Result for {job.company} - {job.role}:")
            print(f"  • Legitimacy: {res['legitimacy_status']} ({res['legitimacy_confidence']})")
            print(f"  • Remote:     {res['remote_status']} ({res['remote_confidence']})")
            print(f"  • Geo:        {res['geographic_restriction']}")
            print(f"  • Status:     {res['final_status']}")
    else:
        results = pipeline.verify_all_discovered(limit=args.limit)
        print(f"\nProcessed {len(results)} jobs.")
        for r in results:
            print(f"[{r['final_status']}] {r['company']} - {r['role']} | Remote: {r['remote_status']} | Legit: {r['legitimacy_status']}")


if __name__ == "__main__":
    main()
