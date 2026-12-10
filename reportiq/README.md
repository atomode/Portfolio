# ReportIQ: self-service reporting for TPA claims data

**[Live demo](https://atomode.github.io/Portfolio/reportiq/)** · React 19 · TypeScript · Recharts · dnd-kit · Claude API

ReportIQ is a reporting prototype for a third-party administrator (TPA) of self-funded employer health plans. Account managers and claims teams can answer their own questions without filing a ticket with the data team: they read the dashboards, build a report by dragging fields, ask Claude to explain what the numbers mean, and schedule the report to arrive by email every week.

It runs fully in the browser on a synthetic dataset, so the live demo works without a backend or an API key.

![Dashboard](docs/dashboard.png)

## What it does

| Feature | Details |
|---|---|
| **Dashboards** | Six KPIs (total paid, paid PMPM, claims, denial rate, days to process, out-of-network share) with change against the prior period, plus trend and breakdown charts. Filter by employer and period. |
| **Drag-and-drop report builder** | Drag dimensions into *Group by* or *Filters* and measures into *Values*; switch between bar, stacked, line, pie and table views; save, copy, delete and export to CSV. Fields can also be added by click or keyboard. |
| **AI-generated analysis** | Sends the aggregated report to Claude (`claude-opus-5-5` by default) and streams back a summary, key findings, watch items and next steps. Without an API key a rule-based analyst produces the same sections, so the demo is never empty. |
| **Scheduled delivery** | Daily, weekly or monthly schedules with recipients, HTML email or CSV, and an optional AI summary. The in-app scheduler delivers to an Outbox with an email preview and CSV attachment; `npm run deliver` runs the same engine headless from cron or CI. |

![Report builder with AI analysis](docs/report-builder.png)

## The data

`src/lib/data.ts` generates the dataset from a fixed seed every time the page loads, so every visitor sees the same numbers: 8 fictional employers, about 4,400 members with enrollment spans, and about 97,000 medical, pharmacy, dental, vision and behavioral-health claims from December 2024 to November 2026. No real people or organizations are represented.

Five patterns are planted on purpose, so the dashboards and the analysis have something real to find, and the tests check that each one is present:

1. Harbor Logistics has a specialty-drug cluster from April 2026 that pushes its pharmacy spend up.
2. Summit Ridge Schools uses out-of-network providers at roughly 2.5 times the rate of the rest of the book.
3. A payer policy change in July 2026 causes a spike in "missing prior authorization" denials (denial rate up from about 7% to 11%).
4. Respiratory claims rise every winter.
5. Average processing time falls from about 14 days to about 6 as auto-adjudication rolls out.

**PMPM is computed correctly.** Paid per member per month divides paid claims by *member months from enrollment*, not by members who had claims. Claim-level dimensions (claim type, network, status) do not split the denominator, so PMPM by claim type adds up to total PMPM. The tests check this.

## How the AI analysis works

- **Only aggregates leave the browser.** The prompt contains the report definition and the aggregated table (at most 150 rows); claim IDs and member-level rows are never sent. *View prompt* shows exactly what is sent.
- **Request settings:** streaming, adaptive thinking, `effort: medium`, and server-side refusal fallback (`fallbacks: "default"`), so a declined request is retried on a fallback model instead of failing. See `src/lib/claude.ts`.
- **Grounding:** the system prompt requires every number to come from the table or from arithmetic that is shown, a fixed section structure, and a statement when the data cannot support a conclusion. The prompt also states that the latest month is incomplete, so the model does not report a false drop.
- **Demo mode** (`src/lib/analysis.ts`) finds trend changes, concentration and outliers, and flags small groups, using the same section headings.

## Scheduled delivery

![Scheduled delivery outbox](docs/scheduled-delivery.png)

Schedule logic is in `src/lib/schedule.ts` and is unit tested: next-run calculation for daily, weekly and monthly schedules, month and year rollover, pause and resume, and catch-up, where missed runs collapse into one delivery instead of a burst.

- **In the browser**, the scheduler checks every 15 seconds while the page is open and catches up on load. *Create demo schedule* fires in about two minutes, and *Run now* delivers immediately.
- **Headless:** *Export for CLI delivery* downloads `delivery.config.json`, then:

```bash
npm run deliver                                  # deliver every schedule that is due
npm run deliver -- --force                       # deliver all enabled schedules now
ANTHROPIC_API_KEY=... npm run deliver -- --force # include Claude summaries
```

This writes the HTML email body, the CSV attachment and a `manifest.jsonl` line per delivery to `out/`, and records `lastRunAt` in the config so the next run knows what was sent. To send real email, replace `writeOutput()` in `scripts/deliver.ts` with a mail provider (SES, SendGrid or SMTP).

## Run it

Requires Node 22.18 or later.

```bash
npm install
npm run dev        # http://localhost:5173
npm test           # 23 unit tests: data stories, engine, PMPM, schedules, analysis
npm run build      # type-check and production build
```

To use Claude, open **Settings** and paste an API key from the Claude Console.

## Architecture

```
src/
  lib/                 pure TypeScript, shared by the app, the tests and the CLI
    data.ts            seeded synthetic TPA dataset
    engine.ts          ReportSpec -> aggregated table (group by, filters, measures, PMPM, CSV)
    fields.ts          dimension and measure catalogue, formatting
    analysis.ts        Claude prompt and rule-based demo analysis
    claude.ts          streaming Claude API call (SDK loaded on demand)
    schedule.ts        next-run and due logic
    delivery.ts        email HTML and CSV rendering
  components/          Dashboard, Builder (dnd-kit), AnalysisPanel, Schedules, Outbox, Settings
scripts/deliver.ts     headless delivery for cron or CI
```

The report engine is a pure function, `runReport(dataset, spec)`. The browser, the tests and the delivery script all run the same code, so a scheduled report always matches what the user built on screen.

## Security notes and limits

This is a portfolio prototype, and these shortcuts were taken on purpose:

- **API key in the browser.** In this static demo the key is kept in `sessionStorage` and sent only to `api.anthropic.com`. In production, the Claude call belongs on a backend (the delivery script already shows the server-side path) so the key never reaches the client. Authorization and the PHI boundary would sit there too.
- **No real email.** The browser writes to an Outbox, and the CLI writes files.
- **The in-browser scheduler runs only while the tab is open.** Production scheduling belongs in a job runner; `scripts/deliver.ts` is that piece.
- **The data is synthetic and in memory.** Against a warehouse, `runReport` would become a SQL generator over the same `ReportSpec`.
