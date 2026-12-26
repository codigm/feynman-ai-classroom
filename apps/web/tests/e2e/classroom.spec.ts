import { expect, test } from "@playwright/test";

test.describe("Feynman AI Classroom End-to-End Flow", () => {
  test("lobby -> room modals above tldraw -> STT drift & hand raise -> report -> SRE console", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: "Feynman AI Classroom" }),
    ).toBeVisible();

    await page
      .getByPlaceholder("e.g., How the JavaScript Event Loop Works")
      .fill("Binary Search Trees E2E");
    await page.getByRole("button", { name: /Enter Whiteboard Room/i }).click();

    await expect(page).toHaveURL(/\/room\/.+/, { timeout: 25_000 });
    await expect(page.getByText("Binary Search Trees E2E")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText(/Sync: connected/i)).toBeVisible({
      timeout: 15_000,
    });

    // Open Pre-Flight Grounding modal and verify tldraw UI does not sit on top of modal inputs
    await page.getByRole("button", { name: /MCP Context & Docs/i }).click();
    const modalHeading = page.getByRole("heading", {
      name: /MCP Context & Pre-Flight Grounding/i,
    });
    await expect(modalHeading).toBeVisible();

    const firstClarifyInput = page.getByPlaceholder(/Clarify "/i).first();
    await expect(firstClarifyInput).toBeVisible();
    const hitCheck = await firstClarifyInput.evaluate((el) => {
      const rect = el.getBoundingClientRect();
      const topEl = document.elementFromPoint(
        rect.left + rect.width / 2,
        rect.top + rect.height / 2,
      );
      return topEl === el || el.contains(topEl);
    });
    expect(hitCheck).toBe(true);

    // Approve checklist and close modal cleanly
    await firstClarifyInput.fill("Focus on ordered node invariant and O(h) search.");
    await page
      .getByRole("button", { name: /Approve Checklist & Re-evaluate/i })
      .click();
    await expect(
      page.getByText(/Context threshold (met|satisfied)/i).first(),
    ).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "Close modal" }).click();
    await expect(modalHeading).toBeHidden();

    // Open Safety Gates modal and ensure hit-testing stays inside modal over tldraw
    await page.getByRole("button", { name: /Safety Gates/i }).click();
    const gateHeading = page.getByRole("heading", {
      name: /Human Approval Write Gate/i,
    });
    await expect(gateHeading).toBeVisible();
    const gateBoxHit = await gateHeading.evaluate((el) => {
      const rect = el.getBoundingClientRect();
      const topEl = document.elementFromPoint(
        rect.left + rect.width / 2,
        rect.top + rect.height / 2,
      );
      return topEl === el || el.contains(topEl);
    });
    expect(gateBoxHit).toBe(true);
    await page.getByRole("button", { name: /Prepare Board Reset/i }).click();
    const approveGateBtn = page.getByRole("button", {
      name: /Approve Selected/i,
    });
    await expect(approveGateBtn).toBeVisible({ timeout: 10_000 });
    await approveGateBtn.click();
    await expect(page.getByText(/Approved & executed 1 item/i)).toBeVisible({
      timeout: 10_000,
    });
    await page.getByRole("button", { name: "Close modal" }).click();
    await expect(gateHeading).toBeHidden();

    // Test Speech Verification Ticker + Call on + Answered + Check Class buttons
    await page.getByRole("button", { name: /Test STT Drift/i }).click();
    await expect(page.getByText(/hueristic/i)).toBeVisible();
    const callOnBtn = page.getByRole("button", { name: /Call on/i }).first();
    await expect(callOnBtn).toBeVisible({ timeout: 10_000 });
    await callOnBtn.click();
    const answeredBtn = page.getByRole("button", { name: /^Answered$/i }).first();
    await expect(answeredBtn).toBeVisible({ timeout: 10_000 });
    await answeredBtn.click();

    await page.getByRole("button", { name: /Check Class/i }).click();
    await expect(
      page
        .getByRole("button", { name: /Call on/i })
        .or(page.getByText(/Checked class|All students are following along/i))
        .first(),
    ).toBeVisible({ timeout: 10_000 });

    // End session and inspect evaluation report
    await page.getByRole("button", { name: /End & Evaluate/i }).click();
    await expect(page).toHaveURL(/\/reports\/.+/, { timeout: 25_000 });
    const reportPath = new URL(page.url()).pathname;
    const roomId = reportPath.split("/").pop();
    await expect(page.getByText(/Feynman Mastery Report/i)).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText("completed", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: /Back to Lobby/i })).toBeVisible();
    await expect(page.getByRole("link", { name: /Back to Room/i })).toHaveCount(0);
    await expect(page.getByText(/Export PDF/i)).toBeVisible();
    await expect(page.getByText(/Raw event payload/i)).toBeVisible();

    // Navigating back to the completed room locks out live whiteboard and shows Completed status
    await page.goto(`/room/${roomId}`);
    await expect(page.getByText(/Session Completed/i)).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByRole("button", { name: /Check Class/i })).toHaveCount(0);

    // Lobby shows session as Completed and links to report
    await page.goto("/");
    await expect(page.getByText("Completed", { exact: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByRole("link", { name: /View Report/i }).first()).toBeVisible();

    // Verify AI SRE Console renders and simulates crash cleanly
    await page.goto("/sre");
    await expect(
      page.getByRole("heading", { name: /AI SRE Triangulation Loop/i }),
    ).toBeVisible({ timeout: 25_000 });
    await page.getByRole("button", { name: /Simulate Route Crash/i }).click();
    await expect(
      page.getByText("ready_for_human_review", { exact: true }),
    ).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: /Approve Fix PR/i }).click();
    await expect(
      page.getByText("merged_approved", { exact: true }),
    ).toBeVisible({ timeout: 15_000 });
  });
});
