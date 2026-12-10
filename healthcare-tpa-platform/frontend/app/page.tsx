"use client";

import Link from "next/link";
import { Badge, Card, PageHeader, Stat, Table, Td, planColor, useData } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dateTime, money, titleCase } from "@/lib/format";
import type { AuditEvent, Dashboard, Page } from "@/lib/types";

const TYPES = ["medical", "dental", "vision"];
const BAR = { medical: "bg-sky-600", dental: "bg-violet-600", vision: "bg-amber-500" } as Record<string, string>;

export default function DashboardPage() {
  const { user, can } = useAuth();
  const { data: d } = useData<Dashboard>("/dashboard");
  const { data: audit } = useData<Page<AuditEvent>>(can("audit:read") ? "/audit/events?limit=8" : null);
  const max = d ? Math.max(1, ...Object.values(d.enrollments_by_plan_type)) : 1;

  return (
    <>
      <PageHeader title="Dashboard" subtitle={user?.role === "employer_hr" ? "Your organization's benefits at a glance" : "Book of business across all employer groups"} />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Employer groups" value={d?.employers ?? "–"} hint={`${d?.plans ?? "–"} plans offered`} />
        <Stat label="Covered lives" value={d?.members.toLocaleString() ?? "–"} hint={`${d?.subscribers ?? "–"} employees + dependents`} />
        <Stat label="Active enrollments" value={d?.active_enrollments.toLocaleString() ?? "–"} />
        <Stat label="Monthly premium" value={d ? money(d.monthly_premium_total) : "–"} hint="Billed on subscriber enrollments" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Active enrollments by plan type">
          <div className="space-y-4">
            {TYPES.map((t) => {
              const n = d?.enrollments_by_plan_type[t] ?? 0;
              return (
                <div key={t}>
                  <div className="mb-1 flex justify-between text-sm">
                    <span className="text-slate-600">{titleCase(t)}</span>
                    <span className="font-medium tabular-nums text-slate-900">{n.toLocaleString()}</span>
                  </div>
                  <div className="h-2.5 rounded-full bg-slate-100">
                    <div className={`h-2.5 rounded-full ${BAR[t]}`} style={{ width: `${(n / max) * 100}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </Card>

        {can("audit:read") ? (
          <Card title="Recent activity" className="lg:col-span-2" actions={<Link href="/audit" className="text-xs text-teal-700 hover:underline">Full audit log →</Link>}>
            <Table head={["When", "Who", "Action", "Entity"]} empty={audit?.items.length === 0}>
              {audit?.items.map((e) => (
                <tr key={e.id}>
                  <Td className="text-slate-500">{dateTime(e.occurred_at)}</Td>
                  <Td>{e.actor_email ?? "—"}</Td>
                  <Td><Badge color={e.action.startsWith("member.phi") ? "red" : e.action.startsWith("auth") ? "gray" : "blue"}>{e.action}</Badge></Td>
                  <Td className="font-mono text-xs text-slate-500">{e.entity_type ? `${e.entity_type}/${e.entity_id?.slice(0, 8)}` : "—"}</Td>
                </tr>
              ))}
            </Table>
          </Card>
        ) : (
          <Card title="Quick links" className="lg:col-span-2">
            <div className="flex flex-wrap gap-3 text-sm">
              <Link className="text-teal-700 hover:underline" href="/members">Find a member →</Link>
              <Link className="text-teal-700 hover:underline" href="/enrollments">Review enrollments →</Link>
              <Link className="text-teal-700 hover:underline" href="/employers">Employer groups →</Link>
            </div>
            <div className="mt-4 flex gap-2">{TYPES.map((t) => <Badge key={t} color={planColor(t)}>{t}</Badge>)}</div>
          </Card>
        )}
      </div>
    </>
  );
}
