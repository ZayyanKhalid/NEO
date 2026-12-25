import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const slow = process.env.CI ? 4 : 1; // GitHub's computers have no graphics chip

const users: { email: string; password: string }[] = JSON.parse(readFileSync("../demo/accounts.json", "utf8")).users;
async function login(page: Page, who: string) {
  const u = users.find((x) => x.email.startsWith(who))!;
  await page.goto("/login");
  await page.getByLabel("Email").fill(u.email);
  await page.getByLabel("Password").fill(u.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((x) => !x.pathname.startsWith("/login"));
}
async function clean(page: Page, name: string) {
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect.soft(r.violations.map((v) => `${name}: ${v.id} ${v.nodes.slice(0, 3).map((n) => n.target).join(" | ")}`)).toEqual([]);
}

/** Opens the final screen. An early stop is allowed only where the test says so. */
async function finalReview(page: Page) {
  await page.getByRole("link", { name: "Open the final review" }).click({ timeout: 110_000 * slow });
  await expect(page.getByRole("region", { name: "Draft report" })).toBeVisible({ timeout: 30_000 * slow });
}
const painted = (page: Page, name: string, test: (r: number, g: number, b: number) => boolean) => () => page.getByRole("group", { name, exact: true }).locator("canvas").first().evaluate((c: HTMLCanvasElement, src) => {
  if (!c.width || !c.height) return 0; // not drawn yet, so ask again
  const f = new Function(`return ${src}`)() as (r: number, g: number, b: number) => boolean, d = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
  let n = 0;
  for (let i = 0; i < d.length; i += 4) if (f(d[i], d[i + 1], d[i + 2])) n++;
  return n;
}, test.toString());

test("one review: upload to approved report, then the next scan is compared", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await login(page, "doctor");
  await page.getByRole("link", { name: "Cases", exact: true }).click();
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByLabel("Case ID", { exact: true }).fill("E2E-001");
  await page.getByRole("button", { name: "Create case" }).click();
  await expect(page.getByText("Consent is missing")).toBeVisible();

  const second = ["t1ce", "flair", "t1", "t2"].map((x) => `../data/demo_scans/demo-a-second-${x}.nii.gz`);
  for (const [file, date] of [["../data/demo_scans/demo-a-dicom.zip", "2026-08-12"], [second, "2026-11-18"]] as [string | string[], string][]) {
    const dicom = typeof file === "string";
    await page.getByRole("main").getByRole("link", { name: "Upload scan" }).click();
    if (dicom) await page.getByRole("button", { name: "Yes, record consent" }).click();
    await page.getByLabel("Scan files").setInputFiles(file);
    await page.getByLabel("Scan date").fill(date);
    await page.getByRole("button", { name: "Upload and check" }).click();
    await expect(page.getByText("The original file was not kept")).toBeVisible({ timeout: 90_000 * slow });
    if (dicom) await expect(page.getByText(/identifying fields were removed/)).toBeVisible();
    await page.getByRole("button", { name: "Start analysis" }).click();
    await finalReview(page);
    // Everything the doctor needs is on this one screen.
    await expect(page.getByRole("group", { name: "Axial slice", exact: true })).toBeVisible();
    await expect(page.getByLabel(/3D from this scan/)).toBeVisible();
    await expect(page.getByRole("region", { name: "Flags" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Measurements" }).getByText(/ mL/).first()).toBeVisible();
    await expect(page.getByText("Live model output").first()).toBeVisible();
    await expect(page.getByText("AI-generated preliminary report. Not a confirmed diagnosis. Clinical review required.")).toBeVisible();
    await expect(page.getByLabel("Impression")).toHaveValue(/^Suspected brain tumour: .*not a diagnosis/);
    if (!dicom) await expect(page.getByRole("heading", { name: "Change since 2026-08-12" })).toBeVisible();
    const decision = page.getByRole("region", { name: "Your decision" }), approve = decision.getByRole("button", { name: "Approve report" });
    await expect(approve).toBeDisabled();
    if (dicom) { // a correction redrafts the report on the same screen
      const signs = page.getByRole("region", { name: "AI tumour findings" });
      await signs.getByLabel("Swelling around the tumour, Your answer").selectOption("no");
      await decision.getByRole("button", { name: "Update the draft" }).click();
      await expect(page.getByText(/, version 2$/)).toBeVisible({ timeout: 60_000 * slow });
      await expect(signs.getByLabel("Swelling around the tumour, Your answer")).toHaveValue("no");
    }
    await page.getByLabel("Your comments (optional)").fill("Discuss at the tumour board.");
    await decision.getByLabel(/I checked the scan/).check();
    await approve.click();
    await page.getByRole("link", { name: "Open the report" }).click({ timeout: 60_000 * slow });
    await expect(page.getByText(/Approved by a doctor/)).toBeVisible();
    await expect(page.getByText("Discuss at the tumour board.")).toBeVisible();
    if (dicom) await expect(page.getByRole("row", { name: /Swelling around the tumour .* Changed to absent/ })).toBeVisible();
    const pdf = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download PDF" }).click();
    expect(readFileSync(await (await pdf).path()).subarray(0, 5).toString()).toBe("%PDF-");
    await page.getByRole("main").getByRole("link", { name: "E2E-001" }).click();
  }
  await page.getByRole("tab", { name: "Follow-up" }).click();
  await expect(page.getByText(/Total tumour volume .* mL to/).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Lesion changes" }).getByRole("row").nth(1)).toBeVisible();
  expect(errors).toEqual([]);
});

test("a scan sent by a machine starts by itself, and the doctor's feedback is kept", async ({ page }) => {
  await login(page, "doctor");
  await page.goto("/upload");
  await page.getByRole("tab", { name: "MRI machine (simulated)" }).click();
  const machine = page.getByRole("region", { name: "Simulated MRI machine" });
  await clean(page, "machine");
  await machine.getByLabel("Case ID").fill("e2e-mri");
  await machine.getByLabel(/has agreed/).check();
  await machine.getByRole("button", { name: "Send to NEO" }).click();
  await expect(machine.getByText("620 images sent")).toBeVisible({ timeout: 60_000 * slow });
  await expect(machine.getByText("The agents started by themselves")).toBeVisible({ timeout: 60_000 * slow });
  await clean(page, "machine after sending");
  await page.getByRole("link", { name: "Dashboard" }).click();
  // nobody touches the page: the dashboard shows the finished draft by itself
  const waiting = page.getByRole("listitem").filter({ hasText: "E2E-MRI" }).filter({ hasText: "Ready for your review" });
  await waiting.getByRole("link", { name: "Open" }).click({ timeout: 110_000 * slow });
  await expect(page.getByText("Sent by a simulated MRI machine")).toBeVisible();
  const decision = page.getByRole("region", { name: "Your decision" });
  await decision.getByRole("button", { name: "Needed small fixes" }).click({ timeout: 30_000 * slow });
  await decision.getByRole("button", { name: "Missed part of it" }).click();
  await clean(page, "review with feedback");
  await decision.getByRole("button", { name: "Good", exact: true }).click(); // changed their mind
  await expect(decision.getByRole("button", { name: "Missed part of it" })).toHaveCount(0);
  await decision.getByLabel(/I checked the scan/).check();
  await decision.getByRole("button", { name: "Approve report" }).click();
  await page.getByRole("link", { name: "Open the report" }).click({ timeout: 60_000 * slow });
  await expect(page.getByText("Started automatically when the scan arrived")).toBeVisible();
  await expect(page.getByText(/overlap by 100%/)).toBeVisible();
  await page.getByRole("main").getByRole("link", { name: "E2E-MRI" }).click();
  await page.getByRole("tab", { name: "Consent" }).click();
  await page.getByRole("listitem").filter({ hasText: "Research and training the AI" }).getByRole("button", { name: "Record consent" }).click();
  await page.getByRole("link", { name: "AI feedback" }).click();
  const row = page.getByRole("row").filter({ hasText: "E2E-MRI" });
  await expect(row.getByText("Ready", { exact: true })).toBeVisible();
  await clean(page, "feedback");
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export for training" }).click();
  expect(readFileSync(await (await file).path()).subarray(0, 2).toString()).toBe("PK");
});

test("the outline can be redrawn on the final screen", async ({ page }) => {
  await login(page, "doctor");
  await page.goto("/cases");
  await page.getByRole("link", { name: "DEMO-002" }).click();
  await page.getByRole("button", { name: "Analyse" }).click();
  await finalReview(page);
  // hold the images back, so the finding is chosen before they arrive
  await page.route("**/volume?*", async (r) => { await new Promise((f) => setTimeout(f, 3000)); await r.continue(); });
  await page.reload();
  const signs = page.getByRole("region", { name: "AI tumour findings" });
  await signs.getByRole("button", { name: "Show on scan: Contrast enhancement" }).click();
  await page.unrouteAll({ behavior: "wait" });
  await expect(page.getByLabel("Overlay")).toHaveValue("signs");
  const blue = painted(page, "Axial slice", (r, g, b) => b > r + 40);
  await expect.poll(blue).toBeGreaterThan(50); // the enhancing part is really drawn
  await page.getByRole("combobox", { name: "Series" }).selectOption({ label: "FLAIR" }); // same grid, so the overlay stays
  await expect.poll(blue, { timeout: 30_000 * slow }).toBeGreaterThan(50);
  await clean(page, "final review");
  const areas = page.getByRole("region", { name: "Measurements" }), first = areas.getByText(/ mL$/).first(), before = await first.innerText();
  await page.getByRole("button", { name: "Paint tumour" }).click();
  const b = (await page.getByRole("group", { name: "Axial slice", exact: true }).boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.42, b.y + b.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.58, b.y + b.height * 0.5, { steps: 6 });
  await page.mouse.up();
  await expect(page.getByText("Save or discard your changes to the outline first.")).toBeVisible();
  await page.getByRole("button", { name: "Save the outline" }).click();
  await expect(page.getByText(/, version 2$/)).toBeVisible({ timeout: 90_000 * slow });
  await expect(page.getByText(/Outline v2: corrected by a doctor/)).toBeVisible();
  expect(await areas.getByText(/ mL$/).allInnerTexts()).not.toEqual([before]);
  await page.getByRole("region", { name: "Your decision" }).getByRole("button", { name: "Reject" }).click();
  await page.getByLabel("Reason for rejecting the report").fill("Browser test");
  await page.getByRole("button", { name: "Reject the report" }).click();
  await expect(page.getByRole("region", { name: "Your decision" })).toHaveCount(0, { timeout: 30_000 * slow });
});

test("a single PNG picture is outlined and reviewed without a size", async ({ page }) => {
  await login(page, "doctor");
  await page.goto("/cases");
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByLabel("Case ID", { exact: true }).fill("E2E-PNG");
  await page.getByRole("button", { name: "Create case" }).click();
  await page.getByRole("main").getByRole("link", { name: "Upload scan" }).click();
  await page.getByRole("button", { name: "Yes, record consent" }).click();
  await page.getByLabel("Scan files").setInputFiles("../data/demo_scans/demo-picture.png");
  await page.getByLabel("Scan date").fill("2026-12-14");
  await page.getByRole("button", { name: "Upload and check" }).click();
  await expect(page.getByText(/no size in millimetres/)).toBeVisible({ timeout: 60_000 * slow });
  await page.getByRole("button", { name: "Start analysis" }).click();
  await finalReview(page); // the demo picture holds no text, so there is no privacy stop
  await expect(page.getByText("Unknown, a picture has no scale").first()).toBeVisible();
  expect((await page.getByRole("group", { name: "Image slice", exact: true }).boundingBox())!.height).toBeGreaterThan(300); // it once had no height on a laptop
  await expect.poll(painted(page, "Image slice", (r, g) => r > g + 40)).toBeGreaterThan(200); // the outline is really drawn
  await clean(page, "final review of a picture");
  await page.getByLabel("I checked the scan, the outline and this report.").check();
  await page.getByRole("button", { name: "Approve report" }).click();
  await expect(page.getByRole("region", { name: "Your decision" })).toHaveCount(0, { timeout: 30_000 * slow });
});

test("a scan the AI cannot read stops early and says why", async ({ page }) => {
  await login(page, "doctor");
  await page.goto("/cases");
  await page.getByRole("link", { name: "DEMO-003" }).click();
  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(page.getByText("Stopped early: the scan is poor or incomplete")).toBeVisible({ timeout: 60_000 * slow });
  await expect(page.getByText("What the coordinator decided")).toBeVisible();
  await expect(page.getByRole("button", { name: "Go on" })).toBeDisabled();
  await clean(page, "early stop");
  await page.getByLabel("Reason").fill("I will look at it myself");
  await page.getByRole("button", { name: "Go on" }).click();
  await finalReview(page);
  await expect(page.getByRole("region", { name: "Flags" }).getByText(/I will look at it myself/)).toBeVisible();
  await expect(page.getByText(/No tumour area is outlined. This does not exclude disease. To mark one/)).toBeVisible();
});

test("workstation works from the keyboard and keeps measurements", async ({ page }) => {
  await login(page, "doctor");
  await page.goto("/cases");
  await page.getByRole("link", { name: "DEMO-001" }).click();
  await page.getByRole("region", { name: "Scans" }).getByRole("link", { name: /MR/ }).last().click();
  const axial = page.getByRole("group", { name: "Axial slice", exact: true });
  const at = page.getByRole("slider", { name: "Axial slice number" });
  const before = Number(await at.inputValue());
  await axial.focus();
  await page.keyboard.press("ArrowUp");
  await expect(at).toHaveValue(String(before + 1));
  await page.keyboard.press("m");
  const b = (await axial.boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.4, b.y + b.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.6, b.y + b.height * 0.5, { steps: 4 });
  await page.mouse.up();
  const panel = page.getByLabel("Findings and annotations");
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(panel.getByRole("button", { name: "Save" })).toHaveCount(0);
  await page.reload();
  await expect(panel.getByRole("button", { name: "axial" })).toBeVisible();
  const slice = await at.inputValue();
  await panel.getByRole("button", { name: /^Area 1/ }).click();
  await expect(at).not.toHaveValue(slice);
  const red = () => axial.locator("canvas").evaluate((c: HTMLCanvasElement) => { const d = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] > d[i + 1] + 50 && d[i] > d[i + 2] + 50) n++; return n; });
  await expect.poll(red).toBeGreaterThan(200); // the marked lesion is really painted on the slice
  await page.getByRole("checkbox", { name: "Tumour" }).first().uncheck();
  await page.getByRole("checkbox", { name: "Swelling" }).first().uncheck();
  await expect.poll(red).toBe(0);
  await clean(page, "workstation");
});

test("each role sees only its own area", async ({ page, browser }) => {
  await login(page, "admin");
  await expect(page.getByRole("heading", { name: "Administration" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Cases" })).toHaveCount(0);
  await page.goto("/cases");
  await expect(page.getByText("Your role cannot open this page")).toBeVisible();
  await page.goto("/admin");
  for (const t of ["Audit log", "System and models", "Knowledge base", "Settings", "Users"]) { await page.getByRole("tab", { name: t }).click(); await expect(page.getByRole("status")).toHaveCount(0); await clean(page, t); }
  await page.getByRole("tab", { name: "Audit log" }).click();
  await expect(page.getByText(/The audit chain is intact/)).toBeVisible();
  const p = await (await browser.newContext()).newPage();
  await login(p, "patient");
  await p.getByRole("button", { name: "اردو" }).click();
  await expect(p.locator("[dir=rtl]").first()).toBeVisible();
  await clean(p, "portal");

  // The doctor links the account by email, and the patient sees the summary only after its release.
  const d = await (await browser.newContext()).newPage(), mail = users.find((x) => x.email.startsWith("patient"))!.email;
  await login(d, "doctor");
  await d.getByRole("link", { name: "Cases", exact: true }).click();
  await expect(d.getByRole("button", { name: "New case" })).toBeVisible(); // the dashboard also links to this case
  await d.getByRole("main").getByRole("link", { name: "DEMO-001" }).first().click();
  await d.getByRole("tab", { name: "Patient summary" }).click();
  await d.getByRole("button", { name: "Unlink account" }).click();
  await expect(d.getByRole("button", { name: "Release to patient" })).toBeDisabled();
  await clean(d, "patient account");
  await d.getByLabel("Email of the patient's account").fill("nobody@demo.example.com");
  await d.getByRole("button", { name: "Link account" }).click();
  await expect(d.getByText(/No active patient account/)).toBeVisible();
  await d.getByLabel("Email of the patient's account").fill(mail);
  await d.getByRole("button", { name: "Link account" }).click();
  await expect(d.getByText("Check that this is the right person")).toBeVisible();
  await p.reload();
  await p.getByRole("button", { name: "English" }).click();
  await expect(p.getByText("Your doctor has not shared a summary yet.")).toBeVisible();
  await d.getByRole("button", { name: "Release to patient" }).click();
  await expect(d.getByText("Released to the patient portal")).toBeVisible();
  await p.reload();
  await p.getByRole("button", { name: "English" }).click();
  await expect(p.getByText(/Your doctor has reviewed your brain scan/)).toBeVisible();
  await p.goto("/dashboard");
  await expect(p.getByText("Your role cannot open this page")).toBeVisible();
});

test("guideline search cites sources and refuses to guess", async ({ page }) => {
  await login(page, "doctor");
  await page.goto("/guidelines");
  await page.getByRole("button", { name: "When are steroids used for tumour edema?" }).click();
  await expect(page.getByText(/Steroids should not be given for edema that causes no or minimal symptoms/)).toBeVisible();
  await page.getByLabel("Question").fill("best pizza in Lahore");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("No suitable passage found")).toBeVisible();
});

for (const theme of ["light", "dark"] as const) test(`pages meet WCAG checks in ${theme} theme and fit a phone`, async ({ page }) => {
  await page.emulateMedia({ colorScheme: theme });
  await page.goto("/");
  await clean(page, "landing");
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await clean(page, "login");
  await login(page, "doctor");
  for (const path of ["/dashboard", "/cases", "/upload", "/jobs", "/reports", "/feedback", "/guidelines", "/account"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("status")).toHaveCount(0);
    await clean(page, path);
  }
  await page.goto("/cases");
  await page.getByRole("link", { name: "DEMO-001" }).click();
  for (const t of ["Clinical history", "Follow-up", "Consent", "Patient summary"]) { await page.getByRole("tab", { name: t }).click(); await expect(page.getByRole("status")).toHaveCount(0); await clean(page, t); }
  await page.getByRole("tab", { name: "Scans and reports" }).click();
  await page.getByRole("region", { name: "Reports" }).getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "Imaging findings" })).toBeVisible();
  await clean(page, "report");
  await page.setViewportSize({ width: 375, height: 812 });
  for (const path of ["/", "/dashboard", "/cases", "/upload", "/feedback", "/guidelines"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0);
  }
});
