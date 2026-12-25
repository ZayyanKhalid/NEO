# Technology choices

| Need | Choice | Why | Considered instead |
|---|---|---|---|
| Web app | Next.js, React, TypeScript, Tailwind | Requested. Good typing and routing | |
| Receiving scans | pynetdicom, inside the backend | The standard method MRI machines use, in a small Python library. Nothing extra to run | Orthanc, a full image store. Better once several hospital systems connect |
| Slice viewer | Our own canvas viewer | Needs only three linked planes, overlays, rulers and painting. Small, no workers to configure | Cornerstone3D. Better once the app needs PACS streaming, many series or DICOM segmentation files |
| 3D | three.js with React Three Fiber | Handles meshes, clipping and picking | VTK.js, stronger for volume rendering |
| API | FastAPI | Typed, documents itself | |
| Database | SQLAlchemy: SQLite locally, PostgreSQL in production | One codebase, no server needed for the demo | |
| Job queue | A database table with an atomic claim and a heartbeat | One less service to run in a small hospital. Work survives a restart | Celery with Redis, better at high volume |
| Agents | LangGraph | Stored checkpoints and real interrupts for people | Hand-written state machine |
| Segmentation | Our own small 3D U-Net, with a published pretrained nnU-Net as second opinion | Ours runs on any laptop and its test patients are known. The nnU-Net learned from other data, so its disagreement means more | nnU-Net as the main model. We cannot test it fairly on our own patients, because it may have learned from them |
| Single pictures | One residual 2D U-Net | The 3D networks need a volume. A 2D network can learn from ordinary pictures that show the skull | Running the 3D networks on one repeated slice |
| Uncertainty | Dropout passes, second-model overlap, distance from training data | Simple and explainable | Calibrated ensembles, which need real data |
| Registration | SimpleITK rigid, mutual information | Suits the same patient on different dates | Deformable, which could hide real tumour change |
| Search | BM25 plus local vectors, merged by rank | Works offline and is easy to audit | Neural embeddings, useful for a larger library |
| PDF | ReportLab | Works offline, shapes Urdu text with extra libraries | |
| Language model | Optional: Qwen3-4B on the same computer | Every sentence then comes from a template, a measurement or a source card | A model on the same computer can be switched on to word the impression and summarise guidance. Its text is checked |
