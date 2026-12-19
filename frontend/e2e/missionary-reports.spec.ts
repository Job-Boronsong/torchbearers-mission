import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const PYTHON_BIN = process.env.PYTHON || 'python';

const TEST_USERS = {
  missionary: {
    username: 'e2e_missionary_user',
    password: 'E2eMissionary!2025',
    firstName: 'Daniel',
    lastName: 'Mensah',
    email: 'e2e-missionary@torchbearers.test',
  },
  reviewer: {
    username: 'e2e_reviewer_user',
    password: 'E2eReviewer!2025',
    firstName: 'Grace',
    lastName: 'Owusu',
    email: 'e2e-reviewer@torchbearers.test',
  },
  nonReviewer: {
    username: 'e2e_plain_user',
    password: 'E2ePlainUser!2025',
    firstName: 'Samuel',
    lastName: 'Boateng',
    email: 'e2e-plain@torchbearers.test',
  },
};

const SUBMITTED_PERIOD = '2025-02';
const SUBMITTED_PERIOD_LABEL = 'February 2025';
const OTHER_SUBMITTED_PERIOD_LABEL = 'March 2025';
const PRIVATE_DRAFT_PERIOD = '2025-01';
const PRIVATE_DRAFT_LABEL = 'January 2025';

const parseCsv = (raw: string): string[][] => {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let inQuotes = false;

  for (let i = 0; i < raw.length; i += 1) {
    const ch = raw[i];
    if (inQuotes) {
      if (ch === '"') {
        if (raw[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(cell);
      cell = '';
    } else if (ch === '\r') {
      if (raw[i + 1] === '\n') {
        i += 1;
      }
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else if (ch === '\n') {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else {
      cell += ch;
    }
  }

  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }

  return rows;
};

const MANDATORY_KEYS = [
  'people_reached',
  'heard_gospel',
  'decisions_follow_christ',
  'referred_follow_up',
  'people_followed_up',
  'successfully_contacted',
  'connected_local_church',
  'enrolled_discipleship',
  'active_disciples',
  'discipleship_sessions',
  'individual_mentoring',
  'group_bible_study',
  'ministry_activities',
  'leadership_training',
] as const;

const runDjangoScript = (script: string) => {
  execFileSync(PYTHON_BIN, ['manage.py', 'shell', '-c', script], {
    cwd: REPO_ROOT,
    stdio: 'pipe',
    env: {
      ...process.env,
    },
  });
};

const seedTestUsers = () => {
  runDjangoScript(`
from django.contrib.auth import get_user_model
from axes.models import AccessAttempt
from core.models import DiscipleshipReport, UserProfile

User = get_user_model()
usernames = [
    "${TEST_USERS.missionary.username}",
    "${TEST_USERS.reviewer.username}",
    "${TEST_USERS.nonReviewer.username}",
]

DiscipleshipReport.objects.filter(missionary__username__in=usernames).delete()
AccessAttempt.objects.filter(username__in=usernames).delete()

def upsert(username, password, first_name, last_name, email, *, is_missionary, is_reviewer, context=""):
    user, _ = User.objects.get_or_create(
        username=username,
        defaults={"first_name": first_name, "last_name": last_name, "email": email, "is_active": True},
    )
    user.first_name = first_name
    user.last_name = last_name
    user.email = email
    user.is_active = True
    user.is_staff = False
    user.is_superuser = False
    user.set_password(password)
    user.save()
    profile, _ = UserProfile.objects.get_or_create(user=user)
    profile.must_change_password = False
    profile.is_missionary = is_missionary
    profile.is_report_reviewer = is_reviewer
    profile.default_ministry_context = context
    profile.save()

upsert(
    "${TEST_USERS.missionary.username}",
    "${TEST_USERS.missionary.password}",
    "${TEST_USERS.missionary.firstName}",
    "${TEST_USERS.missionary.lastName}",
    "${TEST_USERS.missionary.email}",
    is_missionary=True,
    is_reviewer=False,
    context="Accra Central Fellowship",
)
upsert(
    "${TEST_USERS.reviewer.username}",
    "${TEST_USERS.reviewer.password}",
    "${TEST_USERS.reviewer.firstName}",
    "${TEST_USERS.reviewer.lastName}",
    "${TEST_USERS.reviewer.email}",
    is_missionary=False,
    is_reviewer=True,
)
upsert(
    "${TEST_USERS.nonReviewer.username}",
    "${TEST_USERS.nonReviewer.password}",
    "${TEST_USERS.nonReviewer.firstName}",
    "${TEST_USERS.nonReviewer.lastName}",
    "${TEST_USERS.nonReviewer.email}",
    is_missionary=False,
    is_reviewer=False,
)
`);
};

const seedOtherPeriodSubmittedReport = () => {
  runDjangoScript(`
from datetime import date
from django.contrib.auth import get_user_model
from django.utils import timezone
from core.models import DiscipleshipReport

User = get_user_model()
missionary = User.objects.get(username="${TEST_USERS.missionary.username}")
DiscipleshipReport.objects.update_or_create(
    missionary=missionary,
    reporting_period=date(2025, 3, 1),
    defaults={
        "missionary_name": "Daniel Mensah",
        "church_context": "Southern Region Outreach",
        "status": DiscipleshipReport.STATUS_SUBMITTED,
        "submitted_at": timezone.now(),
        "people_reached": 99,
        "heard_gospel": 40,
        "decisions_follow_christ": 8,
        "referred_follow_up": 6,
        "people_followed_up": 5,
        "successfully_contacted": 4,
        "connected_local_church": 3,
        "enrolled_discipleship": 3,
        "active_disciples": 3,
        "discipleship_sessions": 4,
        "individual_mentoring": 2,
        "group_bible_study": 2,
        "ministry_activities": 1,
        "leadership_training": 1,
        "further_engagement": 12,
        "inactive_people": 7,
    },
)
`);
};

const cleanupTestUsers = () => {
  runDjangoScript(`
from django.contrib.auth import get_user_model
from axes.models import AccessAttempt
from core.models import DiscipleshipReport

User = get_user_model()
usernames = [
    "${TEST_USERS.missionary.username}",
    "${TEST_USERS.reviewer.username}",
    "${TEST_USERS.nonReviewer.username}",
]
DiscipleshipReport.objects.filter(missionary__username__in=usernames).delete()
AccessAttempt.objects.filter(username__in=usernames).delete()
User.objects.filter(username__in=usernames).delete()
`);
};

test.describe.configure({ mode: 'serial' });

test.describe('Missionary discipleship reporting end-to-end', () => {
  test.beforeAll(() => {
    seedTestUsers();
  });

  test.afterAll(() => {
    cleanupTestUsers();
  });

  test('unauthenticated visitors see only the sign-in gate at /missionary/reports', async ({ page }) => {
    const runtimeErrors: string[] = [];
    page.on('pageerror', err => runtimeErrors.push(err.message));

    await page.goto('/missionary/reports');

    await expect(page.getByRole('heading', { name: 'Missionary sign-in' })).toBeVisible();
    await expect(page.getByLabel('Username')).toBeVisible();
    await expect(page.getByLabel('Password')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();

    // Private portal surfaces must not render for unauthenticated visitors.
    await expect(page.getByText('Discipleship Reporting Portal')).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Monthly discipleship report' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Save draft' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Submit report' })).toHaveCount(0);
    await expect(page.getByRole('tab', { name: /Mission Review/i })).toHaveCount(0);

    // Private API endpoints must enforce server-side authentication.
    const reportsRes = await page.request.get('/api/reports/');
    expect(reportsRes.status()).toBe(401);

    const reviewRes = await page.request.get('/api/reports/review/');
    expect(reviewRes.status()).toBe(401);

    expect(runtimeErrors).toEqual([]);
  });

  test('missionary signs in, saves a draft, enforces zero-vs-blank mandatory validation, prevents duplicate periods, and submits', async ({
    page,
  }) => {
    const runtimeErrors: string[] = [];
    page.on('pageerror', err => runtimeErrors.push(err.message));

    await page.goto('/missionary/reports');
    await page.getByLabel('Username').fill(TEST_USERS.missionary.username);
    await page.getByLabel('Password').fill(TEST_USERS.missionary.password);
    await page.getByRole('button', { name: 'Sign in' }).click();

    await expect(page.getByText('Discipleship Reporting Portal')).toBeVisible();
    await expect(page.getByText('Daniel Mensah · Missionary')).toBeVisible();
    await expect(page.getByRole('tab', { name: /My Reports/i })).toBeVisible();
    await expect(page.getByRole('tab', { name: /Mission Review/i })).toHaveCount(0);

    // Non-reviewer missionary must be blocked from the review endpoint on the server.
    const forbiddenReviewRes = await page.request.get('/api/reports/review/');
    expect(forbiddenReviewRes.status()).toBe(403);

    // Fill reporting context and partial mandatory indicators (including explicit 0).
    await page.locator('#reporting-period').fill(SUBMITTED_PERIOD);
    await page.locator('#church-context').fill('Northern Region Outreach');
    await page.locator('#m-people_reached').fill('0');
    await page.locator('#m-heard_gospel').fill('5');
    await page
      .locator('#n-testimonies')
      .fill('Two families began hosting weekly Scripture reading in their courtyard.');

    await page.getByRole('button', { name: 'Save draft' }).click();
    await expect(
      page.getByRole('alert').filter({ hasText: `Draft for ${SUBMITTED_PERIOD_LABEL} saved securely.` }),
    ).toBeVisible();

    // Reload to verify session cookie persistence and saved draft in My Reports.
    await page.reload();
    await expect(page.getByText('Daniel Mensah · Missionary')).toBeVisible();
    await page.getByRole('tab', { name: /My Reports/i }).click();

    const draftRow = page.locator('tbody tr').filter({ hasText: SUBMITTED_PERIOD_LABEL });
    await expect(draftRow).toBeVisible();
    await expect(draftRow).toContainText('2 / 14');
    await expect(draftRow).toContainText('draft');
    await draftRow.getByRole('button', { name: 'Continue draft' }).click();

    // Explicit 0 must be preserved after reload, not turned into blank.
    await expect(page.locator('#m-people_reached')).toHaveValue('0');
    await expect(page.locator('#m-heard_gospel')).toHaveValue('5');

    // Submitting with blank mandatory indicators must be rejected while accepting 0.
    await page.getByRole('button', { name: 'Submit report' }).click();
    await expect(
      page
        .getByRole('alert')
        .filter({ hasText: 'Please complete all 14 mandatory indicators' }),
    ).toBeVisible();

    // #m-people_reached (set to 0) must not have a field error, while a blank field must.
    const peopleReachedField = page.locator('.dr-field', {
      has: page.locator('#m-people_reached'),
    });
    await expect(peopleReachedField.locator('.dr-field-error')).toHaveCount(0);

    const blankField = page.locator('.dr-field', {
      has: page.locator('#m-decisions_follow_christ'),
    });
    await expect(blankField.locator('.dr-field-error')).toContainText(
      'Enter 0 if none occurred; blank is not treated as zero.',
    );

    // Fill all remaining mandatory indicators (mixing explicit 0 and positive counts).
    const remainingValues: Record<string, string> = {
      decisions_follow_christ: '0',
      referred_follow_up: '2',
      people_followed_up: '2',
      successfully_contacted: '2',
      connected_local_church: '1',
      enrolled_discipleship: '4',
      active_disciples: '4',
      discipleship_sessions: '6',
      individual_mentoring: '0',
      group_bible_study: '3',
      ministry_activities: '2',
      leadership_training: '0',
    };
    for (const key of MANDATORY_KEYS) {
      if (key in remainingValues) {
        await page.locator(`#m-${key}`).fill(remainingValues[key]);
      }
    }

    // Set one optional indicator to explicit 0 and leave another blank to verify distinction in review.
    await page.locator('#o-further_engagement').fill('0');
    await expect(page.locator('#o-inactive_people')).toHaveValue('');

    await page.getByRole('button', { name: 'Submit report' }).click();
    await expect(
      page.getByRole('alert').filter({
        hasText: `Report for ${SUBMITTED_PERIOD_LABEL} submitted securely. It is now locked for mission leadership review.`,
      }),
    ).toBeVisible();

    // Submitted report must be locked against edits.
    await expect(page.locator('#m-people_reached')).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Save draft' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Submit report' })).toHaveCount(0);

    // Duplicate period prevention: starting a new report for the same month warns and blocks server creation.
    await page.getByRole('button', { name: '+ Start another period' }).click();
    await page.locator('#reporting-period').fill(SUBMITTED_PERIOD);
    await expect(
      page.getByRole('status').filter({
        hasText: `You already have a submitted report for ${SUBMITTED_PERIOD_LABEL}.`,
      }),
    ).toBeVisible();

    await page.locator('#church-context').fill('Duplicate Attempt Context');
    await page.getByRole('button', { name: 'Save draft' }).click();
    await expect(
      page.getByRole('alert').filter({ hasText: /already exists|duplicate/i }),
    ).toBeVisible();

    // Also save an unsubmitted draft for an earlier period to confirm reviewers never see drafts.
    await page.locator('#reporting-period').fill(PRIVATE_DRAFT_PERIOD);
    await page.locator('#church-context').fill('Private Draft Context');
    await page.locator('#m-people_reached').fill('1');
    await page.getByRole('button', { name: 'Save draft' }).click();
    await expect(
      page.getByRole('alert').filter({ hasText: `Draft for ${PRIVATE_DRAFT_LABEL} saved securely.` }),
    ).toBeVisible();

    await page.getByRole('button', { name: 'Sign out' }).click();
    await expect(page.getByRole('heading', { name: 'Missionary sign-in' })).toBeVisible();

    expect(runtimeErrors).toEqual([]);
  });

  test('non-reviewers are blocked while an authorized reviewer inspects the submitted report and records review notes', async ({
    browser,
  }) => {
    // 1. Non-missionary / non-reviewer account sees the access-restricted gate and gets 403 on review APIs.
    const nonReviewerContext = await browser.newContext();
    const nonReviewerPage = await nonReviewerContext.newPage();
    const nonReviewerErrors: string[] = [];
    nonReviewerPage.on('pageerror', err => nonReviewerErrors.push(err.message));

    await nonReviewerPage.goto('/missionary/reports');
    await nonReviewerPage.getByLabel('Username').fill(TEST_USERS.nonReviewer.username);
    await nonReviewerPage.getByLabel('Password').fill(TEST_USERS.nonReviewer.password);
    await nonReviewerPage.getByRole('button', { name: 'Sign in' }).click();

    await expect(
      nonReviewerPage.getByRole('heading', { name: 'Missionary permission required' }),
    ).toBeVisible();
    await expect(nonReviewerPage.getByRole('tab', { name: /Mission Review/i })).toHaveCount(0);

    const blockedReportsRes = await nonReviewerPage.request.get('/api/reports/');
    expect(blockedReportsRes.status()).toBe(403);
    const blockedReviewRes = await nonReviewerPage.request.get('/api/reports/review/');
    expect(blockedReviewRes.status()).toBe(403);

    expect(nonReviewerErrors).toEqual([]);
    await nonReviewerContext.close();

    // 2. Authorized reviewer inspects the submitted report, verifies 0 vs blank, and saves review notes.
    const reviewerContext = await browser.newContext();
    const reviewerPage = await reviewerContext.newPage();
    const reviewerErrors: string[] = [];
    reviewerPage.on('pageerror', err => reviewerErrors.push(err.message));

    await reviewerPage.goto('/missionary/reports');
    await reviewerPage.getByLabel('Username').fill(TEST_USERS.reviewer.username);
    await reviewerPage.getByLabel('Password').fill(TEST_USERS.reviewer.password);
    await reviewerPage.getByRole('button', { name: 'Sign in' }).click();

    await expect(reviewerPage.getByText('Grace Owusu · Reviewer')).toBeVisible();
    await expect(
      reviewerPage.getByRole('heading', { name: 'Submitted discipleship reports' }),
    ).toBeVisible();

    // Unsubmitted missionary draft must never appear in the review queue.
    await expect(
      reviewerPage.locator('tbody tr').filter({ hasText: PRIVATE_DRAFT_LABEL }),
    ).toHaveCount(0);

    const submittedRow = reviewerPage
      .locator('tbody tr')
      .filter({ hasText: SUBMITTED_PERIOD_LABEL })
      .filter({ hasText: 'Daniel Mensah' });
    await expect(submittedRow).toBeVisible();
    await expect(submittedRow).toContainText('submitted');
    await submittedRow.getByRole('button', { name: 'Review' }).click();

    await expect(
      reviewerPage.getByRole('heading', {
        name: `Daniel Mensah — ${SUBMITTED_PERIOD_LABEL}`,
      }),
    ).toBeVisible();

    // Verify 0 vs blank rendering on the review detail view.
    const peopleReachedItem = reviewerPage.locator('.dr-review-item', {
      has: reviewerPage.locator('.dr-review-label', { hasText: /^Number of people reached$/ }),
    });
    await expect(peopleReachedItem.locator('.dr-review-val')).toHaveText('0');

    const heardGospelItem = reviewerPage.locator('.dr-review-item', {
      has: reviewerPage.locator('.dr-review-label', {
        hasText: /^Number of people who heard the Gospel$/,
      }),
    });
    await expect(heardGospelItem.locator('.dr-review-val')).toHaveText('5');

    const furtherEngagementItem = reviewerPage.locator('.dr-review-item', {
      has: reviewerPage.locator('.dr-review-label', {
        hasText: /^Number of people who expressed interest in further engagement$/,
      }),
    });
    await expect(furtherEngagementItem.locator('.dr-review-val')).toHaveText('0');

    const inactivePeopleItem = reviewerPage.locator('.dr-review-item', {
      has: reviewerPage.locator('.dr-review-label', {
        hasText: /^Number of people who stopped responding or became inactive$/,
      }),
    });
    await expect(inactivePeopleItem.locator('.dr-review-val')).toHaveText('Not reported (blank)');

    // Record review notes and mark as reviewed.
    const notesText = 'Reviewed Northern Region report; follow up next month on leadership training.';
    await reviewerPage.locator('#reviewer-notes').fill(notesText);
    await reviewerPage.getByRole('button', { name: 'Mark as reviewed' }).click();

    await expect(
      reviewerPage
        .getByRole('alert')
        .filter({ hasText: 'Report marked as reviewed and review notes saved.' }),
    ).toBeVisible();
    await expect(reviewerPage.getByRole('button', { name: 'Update review notes' })).toBeVisible();

    // Return to queue and reload to verify persisted reviewed status and notes.
    await reviewerPage.getByRole('button', { name: '← Back to submitted reports' }).click();
    await reviewerPage.reload();

    const reviewedRow = reviewerPage
      .locator('tbody tr')
      .filter({ hasText: SUBMITTED_PERIOD_LABEL })
      .filter({ hasText: 'Daniel Mensah' });
    await expect(reviewedRow).toContainText('reviewed');
    await reviewedRow.getByRole('button', { name: 'Review' }).click();
    await expect(reviewerPage.locator('#reviewer-notes')).toHaveValue(notesText);

    expect(reviewerErrors).toEqual([]);
    await reviewerContext.close();
  });

  test('authorized reviewer sees the Discipleship summary card and downloads period-filtered reports and summary CSVs preserving zeros vs blanks', async ({
    browser,
  }) => {
    // Seed a second submitted report for a different month so we can verify period filtering.
    seedOtherPeriodSubmittedReport();

    const reviewerContext = await browser.newContext({ acceptDownloads: true });
    const reviewerPage = await reviewerContext.newPage();
    const reviewerErrors: string[] = [];
    reviewerPage.on('pageerror', err => reviewerErrors.push(err.message));

    await reviewerPage.goto('/missionary/reports');
    await reviewerPage.getByLabel('Username').fill(TEST_USERS.reviewer.username);
    await reviewerPage.getByLabel('Password').fill(TEST_USERS.reviewer.password);
    await reviewerPage.getByRole('button', { name: 'Sign in' }).click();

    const summaryCard = reviewerPage.locator('section.dr-summary-card');
    await expect(summaryCard).toBeVisible();
    await expect(
      summaryCard.getByRole('heading', { name: 'Discipleship summary (2 reports)' }),
    ).toBeVisible();
    await expect(
      reviewerPage.locator('tbody tr').filter({ hasText: OTHER_SUBMITTED_PERIOD_LABEL }),
    ).toBeVisible();

    // Filter the review queue to the active February 2025 period.
    await reviewerPage.locator('#filter-period').fill(SUBMITTED_PERIOD);
    await reviewerPage.getByRole('button', { name: 'Filter' }).click();

    await expect(
      summaryCard.getByText(`Period totals · ${SUBMITTED_PERIOD_LABEL}`),
    ).toBeVisible();
    await expect(
      summaryCard.getByRole('heading', { name: 'Discipleship summary (1 report)' }),
    ).toBeVisible();
    await expect(reviewerPage.locator('tbody tr')).toHaveCount(1);
    await expect(
      reviewerPage.locator('tbody tr').filter({ hasText: SUBMITTED_PERIOD_LABEL }),
    ).toBeVisible();
    await expect(
      reviewerPage.locator('tbody tr').filter({ hasText: OTHER_SUBMITTED_PERIOD_LABEL }),
    ).toHaveCount(0);

    // Verify summary card displays explicit 0s as "0" and blank optional indicators as "Not reported (blank)".
    const summaryItem = (label: string) =>
      summaryCard.locator('.dr-review-item', {
        has: reviewerPage.locator('.dr-review-label', { hasText: new RegExp(`^${label}$`) }),
      });

    await expect(summaryItem('Number of people reached').locator('.dr-review-val')).toHaveText('0');
    await expect(
      summaryItem('Number of people who heard the Gospel').locator('.dr-review-val'),
    ).toHaveText('5');
    await expect(
      summaryItem('Number of people who expressed interest in further engagement').locator(
        '.dr-review-val',
      ),
    ).toHaveText('0');
    await expect(
      summaryItem('Number of people who stopped responding or became inactive').locator(
        '.dr-review-val',
      ),
    ).toHaveText('Not reported (blank)');

    // 1. Click "Export reports CSV" and verify the downloaded CSV filename, headers, period filter, and zero-vs-blank cells.
    const reportsDownloadPromise = reviewerPage.waitForEvent('download');
    await reviewerPage.getByRole('button', { name: 'Export reports CSV' }).click();
    const reportsDownload = await reportsDownloadPromise;

    expect(reportsDownload.suggestedFilename()).toBe(`discipleship-reports-${SUBMITTED_PERIOD}.csv`);
    const reportsCsvPath = await reportsDownload.path();
    expect(reportsCsvPath).toBeTruthy();

    const reportsRows = parseCsv(readFileSync(reportsCsvPath!, 'utf-8'));
    expect(reportsRows).toHaveLength(2); // header + 1 matching February 2025 report
    const [reportsHeader, reportRow] = reportsRows;

    expect(reportsHeader.slice(0, 9)).toEqual([
      'Reporting Period',
      'Status',
      'Missionary Name',
      'Missionary Username',
      'Church / Ministry Context',
      'Submitted At',
      'Reviewed At',
      'Reviewed By',
      'Reviewer Notes',
    ]);

    const reportCell = (column: string) => {
      const idx = reportsHeader.indexOf(column);
      expect(idx, `Expected column "${column}" in reports CSV header`).toBeGreaterThanOrEqual(0);
      return reportRow[idx];
    };

    expect(reportCell('Reporting Period')).toBe(SUBMITTED_PERIOD);
    expect(reportCell('Status')).toBe('reviewed');
    expect(reportCell('Missionary Name')).toBe('Daniel Mensah');
    expect(reportCell('Missionary Username')).toBe(TEST_USERS.missionary.username);
    expect(reportCell('Church / Ministry Context')).toBe('Northern Region Outreach');
    expect(reportCell('Number of people reached')).toBe('0');
    expect(reportCell('Number of people who heard the Gospel')).toBe('5');
    expect(reportCell('Number of people who expressed interest in further engagement')).toBe('0');
    expect(reportCell('Number of people who stopped responding or became inactive')).toBe('');

    await expect(
      reviewerPage
        .getByRole('alert')
        .filter({ hasText: `Downloaded discipleship-reports-${SUBMITTED_PERIOD}.csv.` }),
    ).toBeVisible();

    // 2. Click "Export summary CSV" and verify the downloaded CSV filename, headers, totals, and zero-vs-blank cells.
    const summaryDownloadPromise = reviewerPage.waitForEvent('download');
    await reviewerPage.getByRole('button', { name: 'Export summary CSV' }).click();
    const summaryDownload = await summaryDownloadPromise;

    expect(summaryDownload.suggestedFilename()).toBe(`discipleship-summary-${SUBMITTED_PERIOD}.csv`);
    const summaryCsvPath = await summaryDownload.path();
    expect(summaryCsvPath).toBeTruthy();

    const summaryRows = parseCsv(readFileSync(summaryCsvPath!, 'utf-8'));
    expect(summaryRows).toHaveLength(29); // header + 14 mandatory + 14 optional indicators
    expect(summaryRows[0]).toEqual([
      'Section',
      'Indicator',
      'Total',
      'Reports With Value',
      'Explicit Zero Reports',
      'Blank / Not Applicable Reports',
      'Total Matching Reports',
    ]);

    const summaryByIndicator = new Map(summaryRows.slice(1).map(r => [r[1], r]));

    expect(summaryByIndicator.get('Number of people reached')).toEqual([
      'Mandatory',
      'Number of people reached',
      '0',
      '1',
      '1',
      '0',
      '1',
    ]);
    expect(summaryByIndicator.get('Number of people who heard the Gospel')).toEqual([
      'Mandatory',
      'Number of people who heard the Gospel',
      '5',
      '1',
      '0',
      '0',
      '1',
    ]);
    expect(
      summaryByIndicator.get('Number of people who expressed interest in further engagement'),
    ).toEqual([
      'Optional',
      'Number of people who expressed interest in further engagement',
      '0',
      '1',
      '1',
      '0',
      '1',
    ]);
    expect(
      summaryByIndicator.get('Number of people who stopped responding or became inactive'),
    ).toEqual([
      'Optional',
      'Number of people who stopped responding or became inactive',
      '',
      '0',
      '0',
      '1',
      '1',
    ]);

    await expect(
      reviewerPage
        .getByRole('alert')
        .filter({ hasText: `Downloaded discipleship-summary-${SUBMITTED_PERIOD}.csv.` }),
    ).toBeVisible();

    expect(reviewerErrors).toEqual([]);
    await reviewerContext.close();
  });
});
