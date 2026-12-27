"""PostgreSQL tables: users, projects, scans and repair history."""
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    scans: Mapped[list["Scan"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Scan.id.desc()")


class Scan(Base):
    __tablename__ = "scans"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(2000))
    max_pages: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    project: Mapped[Project] = relationship(back_populates="scans")
    pages: Mapped[list["Page"]] = relationship(back_populates="scan", cascade="all, delete-orphan", order_by="Page.id")


class Page(Base):
    __tablename__ = "pages"
    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(2000))
    title: Mapped[str] = mapped_column(Text, default="")
    source_html: Mapped[str] = mapped_column(Text)
    runtime_errors: Mapped[list] = mapped_column(JSON, default=list)
    screenshot: Mapped[str] = mapped_column(String(80), default="")
    scan: Mapped[Scan] = relationship(back_populates="pages")
    violations: Mapped[list["Violation"]] = relationship(back_populates="page", cascade="all, delete-orphan", order_by="Violation.priority.desc()")


class Violation(Base):
    __tablename__ = "violations"
    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    rule: Mapped[str] = mapped_column(String(80))
    impact: Mapped[str] = mapped_column(String(20))
    help: Mapped[str] = mapped_column(Text)
    help_url: Mapped[str] = mapped_column(Text)
    wcag: Mapped[list] = mapped_column(JSON, default=list)
    selector: Mapped[str] = mapped_column(Text)
    html: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    page: Mapped[Page] = relationship(back_populates="violations")
    runs: Mapped[list["RepairRun"]] = relationship(back_populates="violation", cascade="all, delete-orphan", order_by="RepairRun.id.desc()")


class RepairRun(Base):
    __tablename__ = "repair_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    violation_id: Mapped[int] = mapped_column(ForeignKey("violations.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    step: Mapped[str] = mapped_column(String(80), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    seconds: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    violation: Mapped[Violation] = relationship(back_populates="runs")
    candidates: Mapped[list["Candidate"]] = relationship(back_populates="run", cascade="all, delete-orphan", order_by="Candidate.rank")


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("repair_runs.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(Text)
    css: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(Text)
    risk: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(String(10), default="source")
    rank: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=0)
    verdict: Mapped[str] = mapped_column(String(10), default="reject")
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    approval: Mapped[str] = mapped_column(String(10), default="pending")
    run: Mapped[RepairRun] = relationship(back_populates="candidates")
    decisions: Mapped[list["Decision"]] = relationship(cascade="all, delete-orphan", order_by="Decision.id")


class Decision(Base):
    """Every human decision is kept, so the history shows who approved what and when."""
    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    decision: Mapped[str] = mapped_column(String(10))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
