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

# Create SQLAlchemy engine with production-ready pooling
engine_kwargs = {
    "echo": False,
    "pool_pre_ping": True,
}

if settings.database_url.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    # PostgreSQL / MySQL connection pool configuration
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20
    engine_kwargs["pool_recycle"] = 3600

engine = create_engine(
    settings.database_url,
    **engine_kwargs
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Create all tables, apply safe migrations, and seed initial job sources if missing."""
    settings.ensure_directories()
    Base.metadata.create_all(bind=engine)
    
    # Safe migration for existing SQLite & PostgreSQL databases
    with engine.connect() as conn:
        try:
            from sqlalchemy import text
            col_names = []
            if engine.dialect.name == "sqlite":
                result = conn.execute(text("PRAGMA table_info(users)")).fetchall()
                col_names = [r[1] for r in result]
            elif engine.dialect.name == "postgresql":
                result = conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'users'")).fetchall()
                col_names = [r[0] for r in result]

            if "org_id" not in col_names and "id" in col_names:
                conn.execute(text("ALTER TABLE users ADD COLUMN org_id VARCHAR(50)"))
                conn.commit()
            if "telegram_chat_id" not in col_names and "id" in col_names:
                conn.execute(text("ALTER TABLE users ADD COLUMN telegram_chat_id VARCHAR(100)"))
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
