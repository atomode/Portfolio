"use client";

import Link from "next/link";
import { useState } from "react";
import { Badge, Card, PageHeader, Pager, Select, Table, Td, planColor, useData } from "@/components/ui";
import { date, money } from "@/lib/format";
import { TIER_LABEL, type Employer, type Enrollment, type Page } from "@/lib/types";

export default function EnrollmentsPage() {
  const [employerId, setEmployerId] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const { data: employers } = useData<Page<Employer>>("/employers?limit=200");
  const params = new URLSearchParams({ limit: "25", offset: String(offset) });
  if (employerId) params.set("employer_id", employerId);
  if (status) params.set("status", status);
  const { data } = useData<Page<Enrollment>>(`/enrollments?${params}`);

  return (
    <>
      <PageHeader title="Enrollments" subtitle="Plan elections by member, with premium split between employer and employee" />
      <Card>
        <div className="mb-4 flex gap-3">
          <Select value={employerId} onChange={(e) => { setEmployerId(e.target.value); setOffset(0); }}>
            <option value="">All employers</option>
            {employers?.items.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </Select>
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">Any status</option>
            <option value="active">Active</option>
            <option value="terminated">Terminated</option>
          </Select>
        </div>
        <Table head={["Member", "Plan", "Tier", "Effective", "Termed", "Status", "Premium", "Employer", "Employee"]} empty={data?.items.length === 0}>
          {data?.items.map((e) => (
            <tr key={e.id} className="hover:bg-slate-50">
              <Td><Link className="text-teal-700 hover:underline" href={`/members/${e.member_id}`}>{e.member_name}</Link></Td>
              <Td><Badge color={planColor(e.plan_type)}>{e.plan_type}</Badge> <span className="ml-1">{e.plan_name}</span></Td>
              <Td>{TIER_LABEL[e.coverage_tier]}</Td>
              <Td>{date(e.effective_date)}</Td>
              <Td>{date(e.termination_date)}</Td>
              <Td>{e.status === "active" ? <Badge color="green">Active</Badge> : <Badge>Terminated</Badge>}</Td>
              <Td className="tabular-nums">{e.monthly_premium ? money(e.monthly_premium) : <span className="text-xs text-slate-400">dependent</span>}</Td>
              <Td className="tabular-nums">{money(e.employer_monthly)}</Td>
              <Td className="tabular-nums">{money(e.employee_monthly)}</Td>
            </tr>
          ))}
        </Table>
        {data && <Pager {...data} onChange={setOffset} />}
      </Card>
    </>
  );
}
