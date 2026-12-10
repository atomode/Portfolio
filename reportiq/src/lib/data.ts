// Synthetic TPA (third-party administrator) dataset: employers, plans, members,
// enrollment spans and claims. Everything is generated from a fixed seed, so the
// numbers are identical in the browser, in tests and in the delivery script.
// No real people or organizations are represented.
import { logNormal, mulberry32, pick, weighted, type Rng } from './rng.ts';

export const MONTHS: string[] = (() => {
  const out: string[] = [];
  let y = 2024;
  let m = 12;
  for (let i = 0; i < 24; i++) {
    out.push(`${y}-${String(m).padStart(2, '0')}`);
    m++;
    if (m > 12) { m = 1; y++; }
  }
  return out; // 2024-12 .. 2026-11
})();

export interface Employer {
  name: string;
  industry: string;
  region: string;
  employees: number;
  plans: string[];
}

export interface Plan {
  name: string;
  planType: 'PPO' | 'HMO' | 'HDHP';
  costFactor: number;
}

export const PLANS: Plan[] = [
  { name: 'Choice PPO 500', planType: 'PPO', costFactor: 1.12 },
  { name: 'Select HMO', planType: 'HMO', costFactor: 0.9 },
  { name: 'Saver HDHP 3000', planType: 'HDHP', costFactor: 0.82 },
];

export const EMPLOYERS: Employer[] = [
  { name: 'Harbor Logistics', industry: 'Transportation', region: 'Southeast', employees: 420, plans: ['Choice PPO 500', 'Saver HDHP 3000'] },
  { name: 'Summit Ridge Schools', industry: 'Education', region: 'Mountain West', employees: 380, plans: ['Choice PPO 500', 'Select HMO'] },
  { name: 'Brightline Manufacturing', industry: 'Manufacturing', region: 'Midwest', employees: 350, plans: ['Choice PPO 500', 'Select HMO', 'Saver HDHP 3000'] },
  { name: 'Cedar & Pine Hospitality', industry: 'Hospitality', region: 'Southeast', employees: 260, plans: ['Select HMO', 'Saver HDHP 3000'] },
  { name: 'Northwind Software', industry: 'Technology', region: 'Pacific', employees: 240, plans: ['Choice PPO 500', 'Saver HDHP 3000'] },
  { name: 'Lakeview County Government', industry: 'Public Sector', region: 'Midwest', employees: 300, plans: ['Choice PPO 500', 'Select HMO'] },
  { name: 'Meridian Health Partners', industry: 'Healthcare', region: 'Northeast', employees: 210, plans: ['Choice PPO 500', 'Select HMO', 'Saver HDHP 3000'] },
  { name: 'Granite State Credit Union', industry: 'Financial Services', region: 'Northeast', employees: 140, plans: ['Choice PPO 500', 'Saver HDHP 3000'] },
];

export type Relationship = 'Employee' | 'Spouse' | 'Child';

export interface Member {
  id: number;
  employer: string;
  industry: string;
  region: string;
  plan: string;
  planType: string;
  relationship: Relationship;
  gender: 'F' | 'M';
  age: number;
  ageBand: string;
  start: number; // index into MONTHS, inclusive
  end: number; // index into MONTHS, inclusive
}

export interface Claim {
  id: string;
  memberId: number;
  serviceMonth: string;
  quarter: string;
  paidMonth: string;
  employer: string;
  industry: string;
  region: string;
  plan: string;
  planType: string;
  relationship: Relationship;
  gender: 'F' | 'M';
  ageBand: string;
  claimType: string;
  category: string;
  network: 'In-network' | 'Out-of-network';
  status: 'Paid' | 'Denied' | 'Pending';
  denialReason: string;
  billed: number;
  allowed: number;
  paid: number;
  daysToProcess: number;
}

export interface Dataset {
  members: Member[];
  claims: Claim[];
  months: string[];
  generatedFrom: string;
}

export function ageBand(age: number): string {
  if (age < 18) return '0-17';
  if (age < 30) return '18-29';
  if (age < 45) return '30-44';
  if (age < 55) return '45-54';
  if (age < 65) return '55-64';
  return '65+';
}

const CLAIM_TYPES = [
  ['Medical', 0.5],
  ['Pharmacy', 0.3],
  ['Dental', 0.1],
  ['Vision', 0.04],
  ['Behavioral Health', 0.06],
] as const;

const CATEGORIES: Record<string, readonly (readonly [string, number, number])[]> = {
  // [category, weight, median billed $]
  Medical: [
    ['Preventive care', 0.22, 260],
    ['Respiratory', 0.14, 420],
    ['Musculoskeletal', 0.16, 900],
    ['Cardiovascular', 0.1, 1800],
    ['Maternity', 0.04, 6500],
    ['Oncology', 0.03, 9800],
    ['Emergency', 0.09, 2400],
    ['Diagnostic imaging', 0.12, 1300],
    ['Other medical', 0.1, 650],
  ],
  Pharmacy: [
    ['Generic Rx', 0.62, 32],
    ['Brand Rx', 0.3, 420],
    ['Specialty Rx', 0.08, 5200],
  ],
  Dental: [
    ['Preventive dental', 0.65, 180],
    ['Restorative dental', 0.35, 720],
  ],
  Vision: [['Vision exam & materials', 1, 240]],
  'Behavioral Health': [
    ['Therapy session', 0.85, 160],
    ['Inpatient behavioral', 0.15, 7400],
  ],
};

const DENIAL_REASONS = [
  ['Missing prior authorization', 0.3],
  ['Not medically necessary', 0.18],
  ['Duplicate claim', 0.16],
  ['Eligibility not verified', 0.14],
  ['Out-of-network, no coverage', 0.12],
  ['Timely filing exceeded', 0.1],
] as const;

function monthOf(index: number): string {
  return MONTHS[Math.min(index, MONTHS.length - 1)];
}

function quarterOf(month: string): string {
  const [y, m] = month.split('-').map(Number);
  return `${y}-Q${Math.ceil(m / 3)}`;
}

const round2 = (n: number) => Math.round(n * 100) / 100;

function makeMembers(rng: Rng): Member[] {
  const members: Member[] = [];
  let id = 1;
  for (const er of EMPLOYERS) {
    for (let e = 0; e < er.employees; e++) {
      const planName = pick(rng, er.plans);
      const plan = PLANS.find((p) => p.name === planName)!;
      // Hiring / attrition: ~15% join late, ~12% leave early.
      const start = rng() < 0.15 ? Math.floor(rng() * 20) : 0;
      const end = rng() < 0.12 ? Math.min(23, start + 3 + Math.floor(rng() * 18)) : 23;
      const empAge = 22 + Math.floor(rng() * 42);
      const base = { employer: er.name, industry: er.industry, region: er.region, plan: plan.name, planType: plan.planType, start, end };
      const empGender = rng() < 0.52 ? 'F' : 'M';
      members.push({ id: id++, ...base, relationship: 'Employee', gender: empGender, age: empAge, ageBand: ageBand(empAge) });
      if (empAge > 26 && rng() < 0.45) {
        const age = Math.max(21, empAge + Math.floor(rng() * 9) - 4);
        members.push({ id: id++, ...base, relationship: 'Spouse', gender: empGender === 'F' ? 'M' : 'F', age, ageBand: ageBand(age) });
      }
      if (empAge > 27 && empAge < 55 && rng() < 0.4) {
        const kids = 1 + Math.floor(rng() * 3);
        for (let k = 0; k < kids; k++) {
          const age = Math.floor(rng() * 18);
          members.push({ id: id++, ...base, relationship: 'Child', gender: rng() < 0.5 ? 'F' : 'M', age, ageBand: ageBand(age) });
        }
      }
    }
  }
  return members;
}

/**
 * Generates the dataset. The "stories" below are planted on purpose so the
 * dashboards and the AI analysis have something real to find:
 *  1. Harbor Logistics: a specialty-drug cluster starts in 2026-04 and pharmacy spend climbs.
 *  2. Summit Ridge Schools: out-of-network use runs roughly 2.5x the book of business.
 *  3. A payer policy change in 2026-07 drives a spike in "Missing prior authorization" denials.
 *  4. Respiratory claims are seasonal (Dec-Feb).
 *  5. Processing time improves steadily as auto-adjudication rolls out.
 */
export function generateDataset(seed = 20261210): Dataset {
  const rng = mulberry32(seed);
  const members = makeMembers(rng);
  const claims: Claim[] = [];
  let seq = 1;

  for (const m of members) {
    const plan = PLANS.find((p) => p.name === m.plan)!;
    const ageFactor = m.age < 18 ? 0.7 : m.age < 45 ? 0.9 : m.age < 55 ? 1.25 : 1.6;
    for (let mi = m.start; mi <= m.end; mi++) {
      const month = MONTHS[mi];
      const mm = Number(month.slice(5));
      const winter = mm === 12 || mm <= 2;
      const expected = 0.95 * ageFactor;
      // Poisson-ish count via repeated Bernoulli
      let n = 0;
      for (let k = 0; k < 4; k++) if (rng() < expected / 4) n++;
      if (winter && rng() < 0.25) n++;

      for (let c = 0; c < n; c++) {
        const claimType = weighted(rng, CLAIM_TYPES);
        let catList = CATEGORIES[claimType];
        if (claimType === 'Medical' && winter) {
          catList = catList.map(([n2, w, b]) => [n2, n2 === 'Respiratory' ? w * 2.4 : w, b] as const);
        }
        if (claimType === 'Medical' && m.relationship === 'Child') {
          catList = catList.filter(([n2]) => n2 !== 'Maternity' && n2 !== 'Oncology');
        }
        const [category, , median] = (() => {
          const name = weighted(rng, catList.map(([n2, w]) => [n2, w] as const));
          return catList.find(([n2]) => n2 === name)!;
        })();

        // Story 1: specialty drug cluster at Harbor Logistics from 2026-04.
        let medianBilled = median;
        let cat = category;
        if (m.employer === 'Harbor Logistics' && claimType === 'Pharmacy' && mi >= 16 && rng() < 0.16) {
          cat = 'Specialty Rx';
          medianBilled = 7800;
        }

        // Story 2: out-of-network share.
        const oonRate = m.employer === 'Summit Ridge Schools' ? 0.21 : m.planType === 'HMO' ? 0.03 : 0.08;
        const network = claimType !== 'Pharmacy' && rng() < oonRate ? 'Out-of-network' : 'In-network';

        const billed = round2(Math.max(8, logNormal(rng, medianBilled * plan.costFactor, 0.55)));
        const discount = network === 'In-network' ? 0.38 + rng() * 0.14 : 0.08 + rng() * 0.1;
        const allowed = round2(billed * (1 - discount));
        const memberShare = m.planType === 'HDHP' ? 0.3 : m.planType === 'PPO' ? 0.18 : 0.12;
        const oonPenalty = network === 'Out-of-network' ? 0.2 : 0;

        // Story 3: denials, with a prior-auth spike from 2026-07 (index 19).
        let denyRate = 0.065 + (network === 'Out-of-network' ? 0.06 : 0);
        const priorAuthSpike = mi >= 19 && (claimType === 'Medical' || cat === 'Specialty Rx' || cat === 'Brand Rx');
        if (priorAuthSpike) denyRate += 0.07;
        const isLatest = mi >= MONTHS.length - 1;
        const status: Claim['status'] = isLatest && rng() < 0.35 ? 'Pending' : rng() < denyRate ? 'Denied' : 'Paid';
        let denialReason = '';
        if (status === 'Denied') {
          denialReason = priorAuthSpike && rng() < 0.55 ? 'Missing prior authorization' : weighted(rng, DENIAL_REASONS);
          if (network === 'Out-of-network' && rng() < 0.3) denialReason = 'Out-of-network, no coverage';
        }
        const paid = status === 'Paid' ? round2(allowed * (1 - memberShare - oonPenalty)) : 0;

        // Story 5: processing time drifts down from ~14 to ~6 days.
        const baseDays = 14 - (mi / 23) * 8;
        const daysToProcess = Math.max(1, Math.round(logNormal(rng, baseDays, 0.45)) + (status === 'Denied' ? 3 : 0));
        const paidIdx = mi + (daysToProcess > 20 ? 1 : 0);

        claims.push({
          id: `C${String(seq++).padStart(6, '0')}`,
          memberId: m.id,
          serviceMonth: month,
          quarter: quarterOf(month),
          paidMonth: monthOf(paidIdx),
          employer: m.employer,
          industry: m.industry,
          region: m.region,
          plan: m.plan,
          planType: m.planType,
          relationship: m.relationship,
          gender: m.gender,
          ageBand: m.ageBand,
          claimType,
          category: cat,
          network,
          status,
          denialReason,
          billed,
          allowed,
          paid,
          daysToProcess,
        });
      }
    }
  }
  return { members, claims, months: MONTHS, generatedFrom: `seed ${seed}` };
}

let cached: Dataset | null = null;
export function getDataset(): Dataset {
  if (!cached) cached = generateDataset();
  return cached;
}
