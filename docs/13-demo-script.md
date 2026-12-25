# Demonstration script

About 7 minutes. Run `scripts/setup.sh` beforehand. If you use the language model, start it first. Then start both servers and sign in once to warm up the models. The scans are public research scans and the patient details are invented, so **say this first**.

| # | Do | Say | What it is |
|---|---|---|---|
| 1 | Sign in as the doctor account from `demo/accounts.json` | "This is the doctor's queue." | Live |
| 2 | Open case **DEMO-001** | "A fictional patient. The scan is real and public. Our own model never trained on this person." | Prepared in advance |
| 3 | In a new case, **Upload scan**, choose `data/demo_scans/demo-a-dicom.zip` | "Four MRI series with fake identifiers in the files." | Live |
| 4 | Show the result page | "Names and numbers are gone, and quality is checked." | Live |
| 5 | **Start analysis**, stay on **Workflow** | "The coordinator decides what runs next and writes down why." | Live |
| 6 | **Open the final review** | "This is the only screen the doctor needs." | Live model output |
| 7 | Scroll, click the tumour, rotate the 3D view | "The 3D view is built from this outline, not by generative AI." | Live |
| 8 | Open **Other possible causes** and **Guideline items** | "Each has a source. No likelihoods, no doses." | Rules and source cards |
| 9 | Change one AI answer, **Update the draft** | "Only the steps that depend on it run again." | Live |
| 10 | Tick the box, **Approve report**, **Download PDF** | "Nothing was final until now." | Doctor's decision |
| 11 | Open **DEMO-006**, analyse the November scan | "It is compared with the approved scan before the doctor sees it." | Live |
| 12 | Show the volume change on the final screen, about +135% | "Real scans, ten weeks apart. Experts also rated this patient as progressing. We picked this patient because the change is easy to see." | Live |
| 13 | Sign in as the administrator, open **Audit log** | "Every step is here, and the chain shows if anyone changed it." | Live |

**A scan that arrives by itself.** Open **Upload scan** and choose **MRI machine (simulated)**. Enter a new case code, tick consent and choose **Send to NEO**. Say: "This MRI machine is simulated, but it sends the scan with the same method real machines use." The images count up, then the agents start by themselves. Choose **Watch the agents**, and about half a minute later open the final review. Rate the outline, approve, then show **AI feedback**.

To show the machine as a separate program, stay on the dashboard and run `scripts/run-mri-machine.sh` in another Terminal tab. It sends to the waiting case **DEMO-MRI**. Every run counts as a new scan, so a second run in the same case is compared with the first and shows no change.

**Short of time?** DEMO-001 already has one finished analysis, so steps 3 to 10 can be shown from the finished case.

**Other cases.** **DEMO-001** also has a second scan, but its real order is unknown. **DEMO-004** has a tumour that does not enhance, so the answers differ. **DEMO-003** has only one series, so it shows an early stop. **DEMO-005** is a single PNG picture. To show an upload, use `data/demo_scans/demo-picture.png`.

**If something fails.** Show the finished first analysis of DEMO-001 or DEMO-006. Say that it was made earlier by the same workflow, with scripted decisions.
