export type JobRef = { id: string; status: string; gate: string | null } | null;
export type Lesion = {
  id: string; label: number; volume_ml: number; max_diameter_mm: number; extent_mm: number[]; centroid_mm: number[]; centroid_vox: number[]; location: string;
  features: { rim_to_core?: number | null; ring_like?: boolean; picture?: boolean; share_pct?: number; rim_thickness_mm?: number | null };
  uncertainty: { mean_score?: number; pass_std?: number | null; second_model_dice?: number }; review: "pending" | "accepted" | "rejected"; review_reason: string | null;
};
export type Series = { id: string; sequence: string; dims: number[]; spacing: number[]; affine: number[][] | null; is_volume: boolean; is_primary: boolean };
export type Study = {
  id: string; case_id: string; case?: string; study_date: string; modality: string; label: string; provenance: string;
  privacy: { removed_tags: string[]; private_tags_removed: number; burned_in: string; file_kind: string };
  quality: { rating: string; issues: { level: string; code: string; text: string }[]; metrics: Record<string, unknown>; available: string[]; missing: { sequence: string; effect: string }[] };
  series: Series[]; segmentation: { id: string; version: number; source: string; approved: boolean; edema_ml: number; lesions: number; total_ml: number } | null; job: JobRef; warnings: string[];
};
export type StudyFull = Study & { lesions: Lesion[]; artifacts: Record<string, { id: string; meta: { parts?: { name: string; faces: number; mesh_ml: number; voxel_ml: number; difference_pct: number }[] } }> };
export type CaseRow = { id: string; pseudonym: string; age: number | null; sex: string | null; is_demo: boolean; created_at: string; studies: number; last_study: string | null; job: JobRef };
export type ReportRow = { id: string; number: string; status: string; version: number; case_id: string; case: string; study_id: string; study_date: string; job_id: string; created_at: string };
export type Note = { id: string; kind: string; text: string; case_id: string | null; due_date: string | null; done: boolean; at: string };
export type ConsentMap = Record<string, { granted: boolean; at: string; note: string } | undefined>;
export type History = Record<string, boolean | string | number | null | undefined>;
export type CaseFull = CaseRow & {
  history: History; consents: ConsentMap; studies: Study[]; reports: ReportRow[]; reminders: Note[];
  education: { id: string; report_id: string; released: boolean; texts: Record<string, string[]> }[]; portal_linked: boolean; portal_account: { name: string; email: string } | null;
};
export type AgentRun = { agent: string; title: string; status: string; attempt: number; summary: string; error: string | null; tools: string[]; started_at: string; seconds: number | null };
export type Job = {
  id: string; case_id: string; case: string; study_id: string; status: string; gate: string | null; gate_title: string | null; error: string | null; created_at: string; updated_at: string;
  ask: { kind: string; steps: string[]; can_skip?: boolean; manual?: boolean } | null;
  mode: string | null; mode_reason: string | null; agents: AgentRun[]; report_id?: string | null;
  result?: { prepared?: boolean; signs?: Signs; doctor_findings?: Record<string, boolean>; overrides?: { kind: string; title: string; steps: string[]; reason: string }[]; plan?: PlanEntry[]; detection?: Detection; assessment?: { observations: string[]; statement: string; assessment: string }; safety?: Safety };
};
export type SignState = "seen" | "not_seen" | "unclear" | "not_assessable";
export type SignAnswer = { state: SignState; reason: string; measure: string | null; at?: number[] | null; overlay?: number; lesions?: number[] };
export type Signs = { available: boolean; reason?: string; answers: Record<string, SignAnswer> };
export type Detection = { picture?: boolean; second_look?: boolean; available: boolean; reason?: string; agreement_dice?: number | null; series?: string[]; skipped?: string[]; ood?: { out_of_distribution?: boolean; distance?: number; threshold?: number }; models?: { name: string; version: string; training_data: string }[] };
export type Safety = { checked_claims: number; passed: boolean; issues: Flag[] };
export type Flag = { severity: string; code: string; text: string };
export type PlanEntry = { at: string; why: string; run: string[]; skipped: { agent: string; why: string }[]; ahead: string[]; changed: boolean; waits: string | null };
export type Source = { id: string; title: string; organisation: string; year: number; url: string; kind: string; status: string; superseded_by: string | null; read_level: string; verified_on: string | null };
export type Passage = { chunk_id: string; text: string; score?: number; source: Source };
export type Claim = { text: string; citations: string[] };
export type Differential = { name: string; supporting: Claim[]; conflicting: Claim[]; needed: Claim[]; limits?: string };
export type DiagnosisSteps = { items: { label: string; state: "done" | "open"; detail: string; citations: string[] }[]; open: string[]; note: string };
export type Treatment = { id: string; kind: string; text: string; why: string | null; status: string; reason: string | null; sources: Passage[] };
export type Support = {
  status: string; gate: string | null; evidence: { query: string; passages: Passage[] }[]; differential: Differential[] | null; diagnosis_steps: DiagnosisSteps | null;
  assessment: { observations: string[]; statement: string } | null; safety: Safety | null; treatment: Treatment[]; citations: Record<string, Passage>;
};
export type Page<T> = { items: T[]; total: number; page: number; size: number };
export type Change = { status: string; baseline_label: number | null; current_label: number | null; baseline_ml: number; current_ml: number; change_pct: number | null; baseline_mm: number; current_mm: number; location: string };
export type Comparison = {
  id: string; at?: string; baseline_study_id: string; current_study_id: string; summary: string; note: string; concerning: boolean; approved_inputs: boolean; lesions: Change[];
  registration: { similarity: number; brain_overlap: number; acceptable: boolean; method: string };
};
export type Timeline = {
  points: { study_id: string; date: string; label: string; total_ml: number; edema_ml: number; lesions: { label: number; volume_ml: number; max_diameter_mm: number; location: string }[] }[];
  comparisons: Comparison[]; events: { at: string; action: string }[]; note: string;
};
export type Drafted = { earlier_date: string; baseline_total_ml: number; current_total_ml: number; change_pct: number | null; summary: string; note: string; aligned: boolean };
export type Feedback = { rating: "good" | "small_fixes" | "wrong"; reasons: string[]; comment: string };
export type FeedbackSaved = Feedback & { overlap: number | null; at: string };
export type ReportFull = ReportRow & {
  feedback: FeedbackSaved | null; can_rate: boolean;
  can_decide: boolean; versions: { version: number; at: string; by: string; note: string }[]; approvals: { decision: string; version: number; at: string; by: string; comment: string }[]; warnings?: string[];
  content: {
    disclaimer: string; provenance: string; origin: string; wording?: { used: boolean; model?: string; reason?: string }; impression: string; clinician_comments: string; missing_information: string[]; references: Source[]; safety: Flag[]; comparison: Drafted | null;
    patient: { history: string[]; study_date: string; modality: string; clinician: string; automatic?: boolean; age: number | null; sex: string | null; id: string }; imaging: { sequence: string; limitations: string[]; quality: string; missing: { sequence: string }[] };
    findings: { picture?: boolean; lesions: Lesion[]; rejected: number; edema_ml: number; imaging_signs?: { key: string; label: string; ai: SignState | null; measure: string | null; clinician: boolean | null; changed: boolean }[]; models: { name: string; version: string }[] };
  };
};
