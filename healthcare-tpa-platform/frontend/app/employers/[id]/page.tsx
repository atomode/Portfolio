"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Badge, Card, PageHeader, Stat, Table, Td, planColor, useData } from "@/components/ui";
import { date, money } from "@/lib/format";
import { TIER_LABEL, type Employer, type Member, type Page, type Plan, type Tier } from "@/lib/types";

const TIERS: Tier[] = ["employee_only", "employee_spouse", "employee_children", "family"];

export default function EmployerDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: e, error } = useData<Employer>(`/employers/${id}`);
  const { data: plans } = useData<Page<Plan>>(`/plans?employer_id=${id}`);
  const { data: members } = useData<Page<Member>>(`/members?employer_id=${id}&subscribers_only=true&limit=10`);
  if (error) return <p className="text-sm text-rose-600">{error}</p>;
  if (!e) return null;

  return (
    <>
      <PageHeader title={e.name} subtitle={<span className="font-mono">{e.group_number} · EIN {e.ein} · {e.state}</span>} actions={e.is_active ? <Badge color="green">Active</Badge> : <Badge>Inactive</Badge>} />
      <div className="mb-6 grid grid-cols-3 gap-4">
        <Stat label="Plans offered" value={e.plan_count} />
        <Stat label="Covered members" value={e.member_count} />
        <Stat label="Industry" value={<span className="text-lg">{e.industry ?? "—"}</span>} />
      </div>
      <Card title="Plan lineup and monthly rates" className="mb-6">
        <Table head={["Plan", "Type", "Plan year", ...TIERS.map((t) => TIER_LABEL[t].replace("Employee", "EE")), "Employer pays"]} empty={plans?.items.length === 0}>
          {plans?.items.map((p) => (
            <tr key={p.id}>
              <Td className="font-medium">{p.name}<div className="text-xs font-normal text-slate-400">{p.carrier}</div></Td>
              <Td><Badge color={planColor(p.plan_type)}>{p.plan_type}</Badge></Td>
              <Td className="text-slate-500">{p.plan_year_start.slice(0, 4)}</Td>
              {TIERS.map((t) => <Td key={t} className="tabular-nums">{money(p.rates[t])}</Td>)}
              <Td className="tabular-nums">{Number(p.employer_contribution_pct)}%</Td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Employees" actions={<Link className="text-xs text-teal-700 hover:underline" href={`/members?employer_id=${id}`}>All members →</Link>}>
        <Table head={["Name", "Employee #", "SSN", "Hire date"]}>
          {members?.items.map((m) => (
            <tr key={m.id}>
              <Td><Link className="text-teal-700 hover:underline" href={`/members/${m.id}`}>{m.last_name}, {m.first_name}</Link></Td>
              <Td className="font-mono text-xs">{m.employee_number}</Td>
              <Td className="font-mono text-xs">{m.ssn_masked}</Td>
              <Td>{date(m.hire_date)}</Td>
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}
