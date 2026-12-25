from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(In):
    email: EmailStr
    password: str = Field(max_length=200)
    code: str | None = Field(None, max_length=10)


class Register(In):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    password: str = Field(max_length=200)
    organization: str = Field(max_length=200)


class Email(In):
    email: EmailStr


class Token(In):
    token: str = Field(max_length=100)


class Reset(Token):
    password: str = Field(max_length=200)


class Code(In):
    code: str = Field(max_length=10)


class CaseIn(In):
    pseudonym: str = Field(pattern=r"^[A-Z0-9][A-Z0-9\-]{2,30}$")
    age: int | None = Field(None, ge=0, le=120)
    sex: Literal["female", "male", "other"] | None = None


Tri = bool | None


class History(In):
    seizures: Tri = None
    raised_pressure: Tri = None
    focal_deficit: Tri = None
    cognitive_change: Tri = None
    altered_consciousness: Tri = None
    rapid_worsening: Tri = None
    prior_cancer: Tri = None
    fever_infection: Tri = None
    immunosuppression: Tri = None
    prior_surgery: Tri = None
    prior_radiotherapy: Tri = None
    recent_radiotherapy: Tri = None
    prior_chemotherapy: Tri = None
    steroids_now: Tri = None
    diabetes: Tri = None
    tissue: Literal["unknown", "not done", "glioblastoma", "astrocytoma", "oligodendroglioma", "glioma, type not settled", "other tumor", "not a tumor"] | None = None
    idh: Literal["unknown", "mutant", "wild-type"] | None = None
    codel_1p19q: Literal["unknown", "yes", "no"] | None = None
    mgmt: Literal["unknown", "methylated", "unmethylated"] | None = None
    cdkn2ab: Literal["unknown", "deleted", "not deleted"] | None = None
    liver: Literal["normal", "impaired", "unknown"] | None = None
    kidney: Literal["normal", "impaired", "unknown"] | None = None
    blood_count: Literal["normal", "abnormal", "unknown"] | None = None
    kps: int | None = Field(None, ge=0, le=100, multiple_of=10)
    weight_kg: float | None = Field(None, gt=0, le=400)
    medications: str | None = Field(None, max_length=500)
    allergies: str | None = Field(None, max_length=300)
    notes: str | None = Field(None, max_length=2000)


class ConsentIn(In):
    scope: Literal["clinical_ai", "research", "patient_portal"]
    granted: bool
    note: str = Field("", max_length=300)


class PatientLink(In):
    email: EmailStr


class FileSpec(In):
    name: str = Field(max_length=300)
    size: int = Field(gt=0)


class UploadIn(In):
    case_id: str
    files: list[FileSpec] = Field(min_length=1, max_length=3000)
    modality: Literal["MR", "CT"]
    sequence: Literal["auto", "T1", "T1CE", "T2", "FLAIR", "DWI", "ADC", "SWI", "CT", "CTCE"] = "auto"
    study_date: date
    label: str = Field("", max_length=120)
    consent_confirmed: bool

    @field_validator("study_date")
    @classmethod
    def past(cls, v):
        if v > date.today():
            raise ValueError("The study date cannot be in the future.")
        return v


class SimulatorIn(In):
    case_id: str | None = Field(None, max_length=32)
    new_case: CaseIn | None = None
    scan: Literal["demo-a", "demo-b", "demo-c"] = "demo-b"
    consent_confirmed: bool

    @model_validator(mode="after")
    def one_case(self):
        if (self.case_id is None) == (self.new_case is None):
            raise ValueError("Choose a case or enter a new one.")
        return self


class JobIn(In):
    study_id: str
    second_opinion: bool = True


class AreaChange(In):
    id: str
    remove: bool
    reason: str | None = Field(None, max_length=400)


class Confirmed(In):
    enhancement: Tri = None
    dark_centre: Tri = None
    swelling: Tri = None
    midline: Tri = None
    multifocal: Tri = None


class ReviewIn(In):
    action: Literal["continue", "stop", "retry"]
    reason: str = Field("", max_length=400)


class CorrectIn(In):
    """What the doctor changes on the final screen. Anything left out stays as it is."""
    areas: list[AreaChange] = []
    findings: Confirmed = Confirmed()
    reset: list[Literal["enhancement", "dark_centre", "swelling", "midline", "multifocal"]] = []  # back to the AI's answer


class TreatmentDecision(In):
    status: Literal["approved", "rejected"]
    reason: str | None = Field(None, max_length=400)


class ReportEdit(In):
    base_version: int
    impression: str = Field(min_length=5, max_length=4000)
    clinician_comments: str = Field("", max_length=4000)
    note: str = Field("", max_length=300)


class FeedbackIn(In):
    rating: Literal["good", "small_fixes", "wrong"]
    reasons: list[Literal["missed", "too_much", "wrong_place", "swelling", "other"]] = Field([], max_length=5)
    comment: str = Field("", max_length=400)


class ReportDecision(In):
    decision: Literal["approve", "reject"]
    version: int
    comment: str = Field("", max_length=1000)
    followup_date: date | None = None
    feedback: FeedbackIn | None = None


class CompareIn(In):
    baseline_study_id: str
    current_study_id: str


class Ask(In):
    question: str = Field(min_length=3, max_length=300)


class GuidelineIn(In):
    title: str = Field(min_length=5, max_length=200)
    organisation: str = Field(min_length=2, max_length=200)
    year: int = Field(ge=1990, le=2100)
    url: str = Field(pattern=r"^https?://", max_length=400)
    license: str = Field(min_length=2, max_length=100)
    kind: Literal["guideline", "institutional protocol", "review", "study"]
    text: str = Field(min_length=40, max_length=100_000)


class UserIn(In):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    role: Literal["admin", "clinician", "technician", "patient"]
    password: str = Field(max_length=200)


class UserPatch(In):
    role: Literal["admin", "clinician", "technician", "patient"] | None = None
    status: Literal["active", "disabled"] | None = None


class OrgPatch(In):
    retention_days: int | None = Field(None, ge=30, le=36500)
    low_bandwidth: bool | None = None


class Mark(In):
    kind: Literal["ruler", "note"]
    plane: Literal["axial", "sagittal", "coronal", "image"]
    points: list[tuple[float, float, float]] = Field(min_length=1, max_length=2)
    text: str = Field("", max_length=200)


class Marks(In):
    items: list[Mark] = Field(max_length=100)
