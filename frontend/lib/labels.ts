import type { JobRef } from "./types";

export const GATE: Record<string, string> = {
  final_review: "Ready for your review", privacy_review: "A name may be visible in the image", quality_review: "The scan is poor or incomplete", results_conflict: "The two models disagree", model_unsure: "The model is unsure", step_failed: "A step failed after a retry",
};
/** Where a clinician goes to act on whatever the workflow is waiting for. */
export const gateHref = (j: NonNullable<JobRef>, study: string) => (j.gate === "final_review" ? `/studies/${study}` : `/jobs/${j.id}`);

const ACTIONS: Record<string, string> = {
  "case.created": "Created case", "case.viewed": "Opened case", "case.deleted": "Deleted case", "case.history_updated": "Updated history of", "consent.granted": "Recorded consent for", "consent.withdrawn": "Withdrew consent for",
  "scan.received": "Received a scan for", "scan.refused": "Refused a scan for", "feedback.saved": "Gave feedback on the AI outline of", "training.exported": "Exported for training a scan of",
  "study.uploaded": "Uploaded scan to", "study.rejected": "Upload rejected for", "study.viewed": "Viewed scan of", "job.created": "Started analysis of", "job.completed": "Finished analysis of", "job.failed": "Analysis failed for",
  "report.viewed": "Opened report of", "report.edited": "Edited report of", "report.approved": "Approved report of", "report.rejected": "Rejected report of", "report.exported": "Exported report of", "report.shared": "Shared report of",
  "review.quality_review": "Decided on the scan quality of", "review.privacy_review": "Decided on the privacy check of", "review.results_conflict": "Decided on disagreeing models for", "review.model_unsure": "Decided on an unsure model for", "review.step_failed": "Decided on a failed step for", "review.final_review": "Stopped the review of", "report.corrected": "Corrected the draft of", "plan.changed": "Coordinator changed the plan for", "findings.changed": "Changed the tumour findings of", "finding.rejected": "Took out a marked area in", "finding.restored": "Put back a marked area in", "segmentation.edited": "Corrected the outline of",
  "treatment.approved": "Approved a guideline item for", "treatment.rejected": "Rejected a guideline item for", "followup.compared": "Compared scans of", "education.released": "Released patient summary of", "portal.linked": "Linked a patient account to", "portal.unlinked": "Unlinked the patient account of", "mesh.exported": "Exported 3D model of",
  "mask.exported": "Exported mask of", "annotations.saved": "Saved annotations on", "agent.succeeded": "Agent step finished for", "agent.failed": "Agent step failed for", "job.awaiting_review": "Analysis waiting on", "job.stopped": "Stopped analysis of",
};
export const actionLabel = (a: string) => { const t = ACTIONS[a] ?? a.replace(/[._]/g, " "); return t[0].toUpperCase() + t.slice(1); };

export const SOURCE: Record<string, string> = { model: "AI model", manual_start: "empty, no model ran", clinician: "corrected by a doctor", synthetic_truth: "Synthetic demo annotation" };
export const PROVENANCE: Record<string, string> = { synthetic_demo: "Synthetic demo scan", public_demo: "Public research scan", public_demo_lumiere: "Public hospital scan", uploaded: "Uploaded scan", received: "Received from a machine", simulated_mri: "Sent by a simulated MRI machine" };
