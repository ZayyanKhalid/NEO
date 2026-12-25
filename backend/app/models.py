"""Normalised schema. Every clinical row carries org_id so tenant filters are always possible."""
import base64
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, TypeDecorator, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def uid() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def pk():
    return mapped_column(String(32), primary_key=True, default=uid)


def fk(t, **k):
    return mapped_column(String(32), ForeignKey(f"{t}.id", ondelete=k.pop("ondelete", "CASCADE")), index=True, **k)


class EncryptedJSON(TypeDecorator):
    """AES-256-GCM field encryption for clinical text, independent of the database engine."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        from security.crypto import encrypt
        return None if value is None else base64.b64encode(encrypt(json.dumps(value).encode(), "field")).decode()

    def process_result_value(self, value, dialect):
        from security.crypto import decrypt
        return None if value is None else json.loads(decrypt(base64.b64decode(value), "field"))


class Stamp:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Organization(Base, Stamp):
    __tablename__ = "organizations"
    id: Mapped[str] = pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    country: Mapped[str] = mapped_column(String(2), default="PK")
    retention_days: Mapped[int] = mapped_column(Integer, default=365)
    low_bandwidth: Mapped[bool] = mapped_column(Boolean, default=False)


class Role(Base):
    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    permissions: Mapped[list] = mapped_column(JSON)


class User(Base, Stamp):
    __tablename__ = "users"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(ForeignKey("roles.name"))
    password_hash: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | active | disabled
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str | None] = mapped_column(String(200))
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)


class AuthToken(Base, Stamp):
    """Refresh, verification and reset tokens. Only hashes are stored."""
    __tablename__ = "auth_tokens"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users")
    kind: Mapped[str] = mapped_column(String(16))
    family: Mapped[str] = mapped_column(String(32), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)


class PatientCase(Base, Stamp):
    __tablename__ = "patient_cases"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    pseudonym: Mapped[str] = mapped_column(String(32))
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(16))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(32))
    patient_user_id: Mapped[str | None] = mapped_column(String(32), index=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (UniqueConstraint("org_id", "pseudonym"),)


class Consent(Base, Stamp):
    __tablename__ = "consent_records"
    id: Mapped[str] = pk()
    case_id: Mapped[str] = fk("patient_cases")
    scope: Mapped[str] = mapped_column(String(32))  # clinical_ai | research | patient_portal
    granted: Mapped[bool] = mapped_column(Boolean)
    recorded_by: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(String(300), default="")


class ClinicalHistory(Base, Stamp):
    __tablename__ = "clinical_histories"
    id: Mapped[str] = pk()
    case_id: Mapped[str] = fk("patient_cases")
    data: Mapped[dict] = mapped_column(EncryptedJSON)
    recorded_by: Mapped[str] = mapped_column(String(32))


class Study(Base, Stamp):
    __tablename__ = "imaging_studies"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    case_id: Mapped[str] = fk("patient_cases")
    study_date: Mapped[str] = mapped_column(String(10))
    modality: Mapped[str] = mapped_column(String(8))  # MR | CT
    label: Mapped[str] = mapped_column(String(120), default="")
    provenance: Mapped[str] = mapped_column(String(32), default="uploaded")  # uploaded | received | simulated_mri | public_demo | public_demo_lumiere | synthetic_demo
    status: Mapped[str] = mapped_column(String(24), default="validated")
    privacy: Mapped[dict] = mapped_column(JSON, default=dict)
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    warnings: Mapped[list] = mapped_column(JSON, default=list)


class Series(Base, Stamp):
    __tablename__ = "imaging_series"
    id: Mapped[str] = pk()
    study_id: Mapped[str] = fk("imaging_studies")
    sequence: Mapped[str] = mapped_column(String(24), default="unknown")
    contrast: Mapped[bool | None] = mapped_column(Boolean)
    dims: Mapped[list] = mapped_column(JSON)
    spacing: Mapped[list] = mapped_column(JSON)
    affine: Mapped[list | None] = mapped_column(JSON)
    is_volume: Mapped[bool] = mapped_column(Boolean, default=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    storage_key: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    tags: Mapped[dict] = mapped_column(JSON, default=dict)


class Upload(Base, Stamp):
    __tablename__ = "uploaded_files"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    case_id: Mapped[str] = fk("patient_cases")
    user_id: Mapped[str] = mapped_column(String(32))
    files: Mapped[list] = mapped_column(JSON)  # [{name, size}] with received chunk list
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="open")
    error: Mapped[str | None] = mapped_column(String(400))
    study_id: Mapped[str | None] = mapped_column(String(32))


class ModelVersion(Base, Stamp):
    __tablename__ = "model_versions"
    id: Mapped[str] = pk()
    name: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32))
    sha256: Mapped[str] = mapped_column(String(64))
    training_data: Mapped[str] = mapped_column(String(200))
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("name", "version"),)


class Job(Base, Stamp):
    __tablename__ = "analysis_jobs"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    case_id: Mapped[str] = fk("patient_cases")
    study_id: Mapped[str] = fk("imaging_studies")
    created_by: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    # queued | running | awaiting_review | completed | stopped | failed
    second_opinion: Mapped[bool] = mapped_column(Boolean, default=True)
    pending: Mapped[dict | None] = mapped_column(JSON)
    resume: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)
    error: Mapped[str | None] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class AgentExecution(Base):
    __tablename__ = "agent_executions"
    id: Mapped[str] = pk()
    job_id: Mapped[str] = fk("analysis_jobs")
    agent: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16))  # running | succeeded | failed | waiting | skipped
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    summary: Mapped[str] = mapped_column(String(600), default="")
    output: Mapped[dict] = mapped_column(JSON, default=dict)
    tools: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(String(500))


class Segmentation(Base, Stamp):
    __tablename__ = "lesion_segmentations"
    id: Mapped[str] = pk()
    study_id: Mapped[str] = fk("imaging_studies")
    job_id: Mapped[str | None] = mapped_column(String(32), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(24))  # model | clinician
    storage_key: Mapped[str] = mapped_column(String(200))
    edema_ml: Mapped[float] = mapped_column(Float, default=0)
    created_by: Mapped[str] = mapped_column(String(32), default="system")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)


class Lesion(Base, Stamp):
    __tablename__ = "detected_abnormalities"
    id: Mapped[str] = pk()
    segmentation_id: Mapped[str] = fk("lesion_segmentations")
    study_id: Mapped[str] = fk("imaging_studies")
    label: Mapped[int] = mapped_column(Integer)
    volume_ml: Mapped[float] = mapped_column(Float)
    max_diameter_mm: Mapped[float] = mapped_column(Float)
    extent_mm: Mapped[list] = mapped_column(JSON)
    centroid_mm: Mapped[list] = mapped_column(JSON)
    centroid_vox: Mapped[list] = mapped_column(JSON)
    location: Mapped[str] = mapped_column(String(160))
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    uncertainty: Mapped[dict] = mapped_column(JSON, default=dict)
    review: Mapped[str] = mapped_column(String(12), default="pending")  # pending | accepted | rejected
    review_reason: Mapped[str | None] = mapped_column(String(400))


class Artifact(Base, Stamp):
    __tablename__ = "reconstruction_artifacts"
    id: Mapped[str] = pk()
    study_id: Mapped[str] = fk("imaging_studies")
    job_id: Mapped[str | None] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # mesh_glb | heatmap | uncertainty | probability | snapshot
    storage_key: Mapped[str] = mapped_column(String(200))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class Evidence(Base, Stamp):
    __tablename__ = "clinical_evidence"
    id: Mapped[str] = pk()
    job_id: Mapped[str] = fk("analysis_jobs")
    query: Mapped[str] = mapped_column(String(300))
    chunk_id: Mapped[str] = mapped_column(String(80))
    doc_id: Mapped[str] = mapped_column(String(80))
    score: Mapped[float] = mapped_column(Float)


class TreatmentItem(Base, Stamp):
    __tablename__ = "treatment_support_records"
    id: Mapped[str] = pk()
    job_id: Mapped[str] = fk("analysis_jobs")
    kind: Mapped[str] = mapped_column(String(24))  # pathway | caution | monitoring | referral
    text: Mapped[str] = mapped_column(Text)
    why: Mapped[str | None] = mapped_column(EncryptedJSON)
    citations: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    decided_by: Mapped[str | None] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(String(400))


class Report(Base, Stamp):
    __tablename__ = "medical_reports"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    case_id: Mapped[str] = fk("patient_cases")
    study_id: Mapped[str] = fk("imaging_studies")
    job_id: Mapped[str] = fk("analysis_jobs")
    number: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | approved | rejected
    current_version: Mapped[int] = mapped_column(Integer, default=1)


class ReportVersion(Base, Stamp):
    __tablename__ = "report_versions"
    id: Mapped[str] = pk()
    report_id: Mapped[str] = fk("medical_reports")
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(EncryptedJSON)
    edited_by: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(String(300), default="")
    __table_args__ = (UniqueConstraint("report_id", "version"),)


class ReportApproval(Base, Stamp):
    __tablename__ = "report_approvals"
    id: Mapped[str] = pk()
    report_id: Mapped[str] = fk("medical_reports")
    version: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(12))
    comment: Mapped[str] = mapped_column(String(1000), default="")
    content_sha256: Mapped[str] = mapped_column(String(64))


class Feedback(Base, Stamp):
    """What the doctor thought of the AI's outline. One answer per analysis."""
    __tablename__ = "review_feedback"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    case_id: Mapped[str] = fk("patient_cases")
    job_id: Mapped[str] = fk("analysis_jobs", unique=True)
    report_id: Mapped[str] = fk("medical_reports")
    user_id: Mapped[str] = mapped_column(String(32))
    rating: Mapped[str] = mapped_column(String(16))  # good | small_fixes | wrong
    detail: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)  # reasons, comment
    overlap: Mapped[float | None] = mapped_column(Float)  # Dice of the AI's outline and the approved one. Empty when there is nothing to compare


class ReportShare(Base, Stamp):
    __tablename__ = "report_shares"
    id: Mapped[str] = pk()
    report_id: Mapped[str] = fk("medical_reports")
    user_id: Mapped[str] = fk("users")
    shared_by: Mapped[str] = mapped_column(String(32))


class Followup(Base, Stamp):
    __tablename__ = "followup_studies"
    id: Mapped[str] = pk()
    case_id: Mapped[str] = fk("patient_cases")
    baseline_study_id: Mapped[str] = mapped_column(String(32))
    current_study_id: Mapped[str] = mapped_column(String(32))
    result: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(32))


class Notification(Base, Stamp):
    __tablename__ = "notifications"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations")
    case_id: Mapped[str | None] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # review_needed | urgent | reminder | scan_received | scan_refused
    text: Mapped[str] = mapped_column(String(300))
    due_date: Mapped[str | None] = mapped_column(String(10))
    done: Mapped[bool] = mapped_column(Boolean, default=False)


class Education(Base, Stamp):
    __tablename__ = "patient_education"
    id: Mapped[str] = pk()
    case_id: Mapped[str] = fk("patient_cases")
    report_id: Mapped[str] = fk("medical_reports")
    texts: Mapped[dict] = mapped_column(EncryptedJSON)  # {en, ur, roman_ur}
    released: Mapped[bool] = mapped_column(Boolean, default=False)
    released_by: Mapped[str | None] = mapped_column(String(32))


class GuidelineDoc(Base, Stamp):
    __tablename__ = "guideline_documents"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    meta: Mapped[dict] = mapped_column(JSON)
    chunks: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # current | superseded | pending | rejected
    added_by: Mapped[str] = mapped_column(String(32), default="seed")


class AuditLog(Base):
    """Append only; each row commits to the previous row's hash."""
    __tablename__ = "audit_logs"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[str] = mapped_column(String(32))
    org_id: Mapped[str | None] = mapped_column(String(32), index=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(80), default="")
    case_id: Mapped[str | None] = mapped_column(String(32), index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


Index("ix_exec_job_started", AgentExecution.job_id, AgentExecution.started_at)
