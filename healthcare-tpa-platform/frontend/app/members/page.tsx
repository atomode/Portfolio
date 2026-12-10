"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Badge, Button, Card, ErrorNote, Input, PageHeader, Pager, Select, Table, Td, useData } from "@/components/ui";
import { api } from "@/lib/auth";
import { date, titleCase } from "@/lib/format";
import type { Employer, Member, Page } from "@/lib/types";

export default function MembersPage() {
  const searchParams = useSearchParams();
  const [employerId, setEmployerId] = useState(searchParams.get("employer_id") ?? "");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [ssn, setSsn] = useState("");
  const [ssnHits, setSsnHits] = useState<Member[] | null>(null);
  const [ssnError, setSsnError] = useState<string | null>(null);

  const { data: employers } = useData<Page<Employer>>("/employers?limit=200");
  const params = new URLSearchParams({ limit: "25", offset: String(offset), q });
  if (employerId) params.set("employer_id", employerId);
  const { data } = useData<Page<Member>>(`/members?${params}`);
  const empName = (id: string) => employers?.items.find((e) => e.id === id)?.name ?? "";

  async function searchSsn(e: React.FormEvent) {
    e.preventDefault();
    setSsnError(null);
    try {
      // POST, so the SSN never appears in a URL, proxy log or browser history.
      setSsnHits(await api<Member[]>("/members/search", { method: "POST", body: JSON.stringify({ ssn }) }));
    } catch (err) {
      setSsnError((err as Error).message);
    }
  }

  const rows = ssnHits ?? data?.items;
  return (
    <>
      <PageHeader title="Members" subtitle="Employees and their dependents. SSNs are masked; unmasking is permission-gated and audited." />
      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <Input className="max-w-xs" placeholder="Search name or employee #" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); setSsnHits(null); }} />
          <Select value={employerId} onChange={(e) => { setEmployerId(e.target.value); setOffset(0); setSsnHits(null); }}>
            <option value="">All employers</option>
            {employers?.items.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </Select>
          <form onSubmit={searchSsn} className="ml-auto flex items-center gap-2">
            <Input className="w-44 font-mono" placeholder="Exact SSN lookup" value={ssn} onChange={(e) => setSsn(e.target.value)} autoComplete="off" />
            <Button variant="secondary" type="submit">Find</Button>
            {ssnHits && <Button variant="secondary" type="button" onClick={() => { setSsnHits(null); setSsn(""); }}>Clear</Button>}
          </form>
        </div>
        <ErrorNote message={ssnError} />
        {ssnHits && <p className="mb-2 text-xs text-slate-500">{ssnHits.length} match(es) via blind index. The SSN was not decrypted to search.</p>}
        <Table head={["Name", "Relationship", "Employer", "Employee #", "SSN", "Hire date"]} empty={rows?.length === 0}>
          {rows?.map((m) => (
            <tr key={m.id} className="hover:bg-slate-50">
              <Td><Link className="font-medium text-teal-700 hover:underline" href={`/members/${m.id}`}>{m.last_name}, {m.first_name}</Link></Td>
              <Td>{m.relationship_to_subscriber === "self" ? <Badge color="blue">Employee</Badge> : <Badge>{titleCase(m.relationship_to_subscriber)}</Badge>}</Td>
              <Td>{empName(m.employer_id)}</Td>
              <Td className="font-mono text-xs">{m.employee_number ?? "—"}</Td>
              <Td className="font-mono text-xs">{m.ssn_masked}</Td>
              <Td>{date(m.hire_date)}</Td>
            </tr>
          ))}
        </Table>
        {data && !ssnHits && <Pager {...data} onChange={setOffset} />}
      </Card>
    </>
  );
}
