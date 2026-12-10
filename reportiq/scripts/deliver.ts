// Headless scheduled delivery: runs the same report engine as the web app.
//
//   node scripts/deliver.ts                       # deliver every schedule that is due
//   node scripts/deliver.ts --force               # deliver every enabled schedule now
//   node scripts/deliver.ts --config my.json --out out/
//
// Point cron, a GitHub Actions `schedule:` workflow or any job runner at it.
// With ANTHROPIC_API_KEY set, AI summaries come from Claude; otherwise the
// rule-based demo analysis is used. Output is written to --out as .html (email
// body), .csv (attachment) and a manifest line; swap writeOutput() for your mail
// provider (SES, SendGrid, SMTP) to send real email.
import { mkdirSync, readFileSync, writeFileSync, appendFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseArgs } from 'node:util';
import { SYSTEM_PROMPT, buildUserPrompt, demoAnalysis } from '../src/lib/analysis.ts';
import { DEFAULT_MODEL, analyzeWithClaude } from '../src/lib/claude.ts';
import { getDataset } from '../src/lib/data.ts';
import { buildDelivery, type Delivery } from '../src/lib/delivery.ts';
import { runReport, type ReportSpec } from '../src/lib/engine.ts';
import { describe, isDue, type Schedule } from '../src/lib/schedule.ts';

const { values: args } = parseArgs({
  options: {
    config: { type: 'string', default: 'delivery.config.json' },
    out: { type: 'string', default: 'out' },
    force: { type: 'boolean', default: false },
    model: { type: 'string', default: process.env.REPORTIQ_MODEL ?? DEFAULT_MODEL },
  },
});

interface Config { reports: ReportSpec[]; schedules: Schedule[] }
const config = JSON.parse(readFileSync(args.config!, 'utf8')) as Config;
const ds = getDataset();
const now = new Date();
const apiKey = process.env.ANTHROPIC_API_KEY ?? '';
mkdirSync(args.out!, { recursive: true });

function writeOutput(d: Delivery) {
  const stem = `${d.deliveredAt.slice(0, 16).replace(/[:T]/g, '-')}_${d.reportName.replace(/[^\w-]+/g, '_')}`;
  if (d.format === 'html') writeFileSync(join(args.out!, `${stem}.html`), d.html);
  writeFileSync(join(args.out!, `${stem}.csv`), d.csv);
  appendFileSync(join(args.out!, 'manifest.jsonl'), JSON.stringify({ subject: d.subject, to: d.recipients, files: d.format === "html" ? [`${stem}.html`, `${stem}.csv`] : [`${stem}.csv`], analysis: d.analysisSource, at: d.deliveredAt }) + '\n');
  return stem;
}

let sent = 0;
for (const s of config.schedules) {
  if (!s.enabled) continue;
  if (!args.force && !isDue(s, now)) {
    console.log(`skip   ${s.id}  not due (${describe(s)})`);
    continue;
  }
  const spec = config.reports.find((r) => r.id === s.reportId);
  if (!spec) {
    console.warn(`warn   ${s.id}  report ${s.reportId} not found in config`);
    continue;
  }
  let analysis = '';
  let source: Delivery['analysisSource'] = 'none';
  if (s.includeAnalysis) {
    const result = runReport(ds, spec);
    if (apiKey) {
      try {
        analysis = await analyzeWithClaude({ apiKey, model: args.model!, system: SYSTEM_PROMPT, prompt: buildUserPrompt(spec, result), onText: () => {} });
        source = 'claude';
      } catch (e) {
        console.warn(`warn   ${s.id}  Claude failed (${(e as Error).message}); using demo analysis`);
      }
    }
    if (!analysis) { analysis = demoAnalysis(spec, result); source = 'demo'; }
  }
  const d = buildDelivery(ds, spec, { schedule: s, recipients: s.recipients, format: s.format, analysis, analysisSource: source, trigger: 'cli', now });
  const stem = writeOutput(d);
  s.lastRunAt = now.toISOString();
  sent++;
  console.log(`sent   ${s.id}  "${spec.name}" -> ${s.recipients.join(', ')}  [${source} analysis]  ${stem}`);
}

// Persist lastRunAt so the next run knows what was already delivered.
writeFileSync(args.config!, JSON.stringify(config, null, 2) + '\n');
console.log(`${sent} deliver${sent === 1 ? 'y' : 'ies'} written to ${args.out}/`);
