# User guide

## Install
You need Python 3.12, Node.js 20 or later, and about 4 GB of free disk space.

```bash
bash scripts/setup.sh
```

Then start the server and the web app in two terminals:

```bash
bash scripts/run-backend.sh
```

```bash
bash scripts/run-frontend.sh
```

Open http://localhost:3000. The fictional accounts are in `demo/accounts.json`.

## Doctors and technicians

**Start a case.** Open **Cases**, choose **New case** and enter a code from your own register. Never type a name. Add the clinical history, tissue result and molecular tests: they decide which guidance is shown, and anything you leave blank is reported as missing.

**Upload a scan.** Choose the case, confirm consent, then drop in DICOM files, a ZIP, NIfTI, PNG or JPEG. **Only a PNG or JPEG?** The AI outlines the tumour and gives its share of the head in the picture, but no size. Upload one picture at a time, without names or text on it. If the connection drops, choose **Resume upload**. The next page lists what was removed and rates the scan. Automatic marking needs a 3D MRI with T1 after contrast or FLAIR. It is best with all four series: T1, T1 after contrast, T2 and FLAIR. You can select several NIfTI files at once if their names say which series they are, for example `t1ce` or `flair`.

**Scans that arrive by themselves.** A listed MRI machine can send a scan straight to NEO. The patient ID typed at the machine must be the case code, and the case needs consent. The analysis then starts without anyone, and **Reminders and alerts** on the dashboard says so, or says why a scan was not kept. To try it, choose **MRI machine (simulated)** on the **Upload scan** page. It sends public sample scans, and only to fictional cases.

**Follow the analysis.** The **Workflow** tab shows the eight steps as they run and what the coordinator decided. If it stops early, it says why. Give a reason to go on, or stop.

**The final review.** Choose **Open the final review**. One screen shows the scan with the outline, the measurements, the 3D view, the flags and the draft report.

| To do this | Do this |
|---|---|
| Approve | Tick the box, choose **Approve report**. One signature covers everything on the screen |
| Take out an area | **Not a tumour, take out**, give a reason, then **Update the draft** |
| Redraw the outline | **Paint tumour** or **Erase**, then **Save the outline**. The draft updates by itself |
| Change an AI answer | Choose **Present** or **Absent**, then **Update the draft** |
| Change the wording | Edit the text. It is saved when you approve |
| Take out a guideline item | Open **Guideline items**, choose **Take out** |
| Reject | **Reject**, with a reason |
| Rate the AI's outline | One tap above the button, optional. You can also do it later on the report. **AI feedback** in the menu shows the results |

| In the viewer | How |
|---|---|
| Move through slices | Scroll, or arrow keys and Page Up/Down |
| Zoom | Ctrl or ⌘ with scroll, or + and − |
| Window and level | Tool W, or drag with the right button |
| Pan, measure, note | Tools H, M and N |
| Reset the view | Double-click, or 0 |
| Jump to a tumour area | Click it in the list or in 3D |
| See model doubt | **Overlay**: attention, uncertainty or second model (its tumour and swelling together) |
| See the enhancing part and dark centre | **Show on scan** beside the finding, or **Overlay** |

| AI answer | Meaning |
|---|---|
| Seen, Not seen | A firm answer, measured on the outline |
| Unclear | Borderline, or the scan is unlike the training scans |
| Cannot assess | The series that shows this is missing, or nothing is outlined |

**Follow up.** Upload the next scan to the same case. It is compared with the last approved one before you see the draft, and the change in volume is on the final screen. **Follow-up** in the case shows the trend. A PDF made before approval says that it is preliminary.

**Share with a patient.** Approve the report and record portal consent. In **Patient summary**, link the patient's account by email, check the name, then release the summary. An administrator creates patient accounts. One account opens one case. Unlinking takes the summary back.

## Administrators
Manage users, check the audit log, see the models and their checksums, approve guideline documents, and set retention and low-bandwidth mode. You cannot open cases. Nothing is deleted automatically.

## Patients
Sign in to read your summary in English, Urdu or Roman Urdu, see your next visit and change your permissions.

## Common problems

| Message | What to do |
|---|---|
| "Record consent for AI-assisted analysis first" | Open **Consent** in the case |
| "The scan is poor or incomplete" | Repeat the scan, or go on and outline by hand |
| "The two scans could not be aligned" | Compare them side by side. No change is calculated |
| The server says the database is not set up | Run `scripts/setup.sh` |
