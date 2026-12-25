# API

The live reference is at `/api/docs` on a running server, and the schema is at `/api/openapi.json`. This page gives the overview.

- **Sign-in.** `POST /api/auth/login` returns an access token. Send it as `Authorization: Bearer …`. `POST /api/auth/refresh` needs the cookie and the header `X-Neo: 1`.
- **Errors.** `{"error": {"message": "…", "request_id": "…", "fields": […]}}`
- **Volumes.** Raw unsigned bytes, x changing fastest, with the size in `X-Dims`. Add `low=true` for half the size in each direction.

| Area | Endpoints |
|---|---|
| Sign-in | `/auth/login`, `refresh`, `logout`, `me`, `register`, `verify-email`, `forgot-password`, `reset-password`, `mfa/setup`, `mfa/enable` |
| Cases | `/dashboard`, `/cases`, `/cases/{id}`, `…/history`, `…/consents`, `…/timeline`, `…/compare`, `/notifications/{id}/done`, `/education/{id}/release` |
| Imaging | `/uploads`, `/uploads/{id}/{file}/{part}`, `…/complete`, `/studies/{id}`, `…/volume`, `…/mask`, `…/overlay/{kind}`, `…/segmentation`, `…/annotations`, `…/mesh`, `…/seg.nii.gz` |
| Simulated MRI machine | `/simulator`, `/simulator/send`. Off in production |
| Workflow | `/agents`, `/jobs`, `/jobs/{id}`, `…/events`, `…/review` (early stops), `…/correct` (the doctor's changes), `…/support`, `/treatment/{id}` |
| Reports | `/reports`, `/reports/{id}`, `…/decision`, `…/pdf`, `…/share`, `/shared-reports` |
| Feedback | `/feedback`, `/feedback/export` (ZIP for training), `/reports/{id}/feedback` |
| Evidence | `/evidence/ask`, `/guidelines` |
| Administration | `/admin/users`, `/admin/organization`, `/admin/audit`, `/admin/system`, `/admin/guidelines` |
| Patient | `/portal`, `/portal/consents/{scope}/{grant or withdraw}` |
| Health | `/health` |

**DICOM.** When `NEO_DICOM_PORT` is set, NEO also accepts C-STORE and C-ECHO for MR images from the machines in `NEO_DICOM_SENDERS`.

| Role | Can do |
|---|---|
| Clinician | Everything on cases, including review and approval |
| Technician | Cases, uploads and starting analyses. Cannot review or approve |
| Administrator | Users, audit, system, knowledge base. No cases |
| Patient | Own portal only |
