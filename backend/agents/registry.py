"""Who the agents are and which tools each may call. Anything not listed is refused and audited."""
AGENTS = {
    "coordinator": ("Coordinator", ["read_case"]),
    "privacy": ("Privacy and security", ["read_case", "check_consent", "read_privacy_result", "scan_text"]),
    "preprocessing": ("Image preparation", ["read_volume", "assess_quality"]),
    "detection": ("Tumour detection", ["read_volume", "run_models", "write_artifact"]),
    "segmentation": ("Tumour outline", ["read_artifact", "write_segmentation"]),
    "explainability": ("Explainable AI", ["read_volume", "read_artifact", "run_attention_map", "write_artifact"]),
    "reconstruction": ("3D reconstruction", ["read_volume", "read_segmentation", "build_mesh", "write_artifact"]),
    "findings": ("Tumour features", ["read_volume", "read_segmentation", "read_artifact", "write_artifact"]),
    "tumour_assessment": ("Tumour assessment", ["read_case", "read_segmentation"]),
    "comparison": ("Scan comparison", ["read_case", "read_segmentation", "register_studies"]),
    "research": ("Guideline search", ["read_case", "read_segmentation", "search_guidelines", "write_evidence"]),
    "differential": ("Other possible causes", ["read_case", "read_segmentation", "search_guidelines"]),
    "treatment": ("Guideline items", ["read_case", "read_segmentation", "search_guidelines", "write_treatment_options"]),
    "reporting": ("Report writing", ["read_case", "read_segmentation", "write_report_draft"]),
    "safety": ("Claim check", ["read_case", "read_segmentation", "verify_claims"]),
    "monitoring": ("Follow-up", ["read_case", "read_segmentation", "write_reminder"]),
    "education": ("Patient summary", ["read_approved_report", "write_education_draft"]),
}
# The eight parts of the workflow and the agents that do them. The doctor's review has no agent.
STAGES = [("Protect", ["privacy"]), ("Prepare", ["preprocessing"]), ("Detect and outline", ["detection", "segmentation", "explainability", "findings", "tumour_assessment"]), ("Rebuild in 3D", ["reconstruction"]),
          ("Find evidence", ["research", "differential", "treatment"]), ("Check and draft", ["reporting", "safety"]), ("Doctor review", []), ("Follow-up", ["comparison", "monitoring", "education"])]
# No agent has a tool that approves, prescribes, releases to patients, sends messages or changes access.
GATES = {
    "privacy_review": "A name may be visible in the image",
    "quality_review": "The scan is poor or incomplete",
    "results_conflict": "The two models disagree",
    "model_unsure": "The model is unsure",
    "step_failed": "A step failed after a retry",
    "final_review": "Ready for the doctor's review",
}


class ToolDenied(PermissionError):
    pass
