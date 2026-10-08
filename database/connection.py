"""Database connection and session factory."""

import sys
from pathlib import Path
from contextlib import contextmanager
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.models import Base, JobSource, SourceHealth

# Create SQLAlchemy engine
# SQLite needs connect_args check_same_thread=False
connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.database_url,
    echo=False,
    connect_args=connect_args,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Create all tables, apply safe migrations, and seed initial job sources if missing."""
    settings.ensure_directories()
    Base.metadata.create_all(bind=engine)
    
    # Safe migration for existing SQLite databases
    with engine.connect() as conn:
        try:
            from sqlalchemy import text
            result = conn.execute(text("PRAGMA table_info(users)")).fetchall()
            col_names = [r[1] for r in result]
            if "org_id" not in col_names and "id" in col_names:
                conn.execute(text("ALTER TABLE users ADD COLUMN org_id VARCHAR(50)"))
                conn.commit()
        except Exception:
            pass

    seed_initial_sources()


def seed_initial_sources() -> None:
    """Populate default job sources from config/sources.json."""
    sources_cfg = settings.load_sources_config()
    sources_list = sources_cfg.get("sources", [])
    if not sources_list:
        return

    with get_db() as session:
        for src in sources_list:
            existing = session.query(JobSource).filter_by(id=src["id"]).first()
            if not existing:
                new_source = JobSource(
                    id=src["id"],
                    name=src["name"],
                    base_url=src.get("url", ""),
                    source_type=src.get("source_type", "startup_accelerator"),
                    trust_level=src.get("trust_level", "HIGH"),
                    enabled=src.get("is_active", True),
                    allowed_categories_json=src.get("allowed_job_categories", []),
                    remote_support=True,
                    discovery_method="SCRAPE",
                    verification_method="AUTOMATED"
                )
                session.add(new_source)
                session.flush()

                health = SourceHealth(
                    source_id=new_source.id,
                    is_healthy=True,
                    jobs_discovered=0,
                    jobs_rejected=0
                )
                session.add(health)
        session.commit()


@contextmanager
def get_db() -> Generator[Session, None, None]:
    """Provide a transactional database session."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")
