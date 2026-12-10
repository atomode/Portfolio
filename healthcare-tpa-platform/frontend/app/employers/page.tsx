"use client";

import Link from "next/link";
import { useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, Modal, PageHeader, Pager, Table, Td, useData } from "@/components/ui";
import { api, useAuth } from "@/lib/auth";
import type { Employer, Page } from "@/lib/types";

export default function EmployersPage() {
  const { can } = useAuth();
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, reload } = useData<Page<Employer>>(`/employers?limit=25&offset=${offset}&q=${encodeURIComponent(q)}`);
  const [open, setOpen] = useState(false);

  return (
    <>
      <PageHeader title="Employer groups" subtitle="Plan sponsors administered by the TPA" actions={can("employers:write") && <Button onClick={() => setOpen(true)}>New employer</Button>} />
      <Card>
        <div className="mb-4 max-w-xs">
          <Input placeholder="Search name or group number" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} />
        </div>
        <Table head={["Employer", "Group #", "EIN", "State", "Plans", "Members", "Status"]} empty={data?.items.length === 0}>
          {data?.items.map((e) => (
            <tr key={e.id} className="hover:bg-slate-50">
              <Td><Link className="font-medium text-teal-700 hover:underline" href={`/employers/${e.id}`}>{e.name}</Link><div className="text-xs text-slate-400">{e.industry}</div></Td>
              <Td className="font-mono text-xs">{e.group_number}</Td>
              <Td className="font-mono text-xs">{e.ein}</Td>
              <Td>{e.state}</Td>
              <Td className="tabular-nums">{e.plan_count}</Td>
              <Td className="tabular-nums">{e.member_count}</Td>
              <Td>{e.is_active ? <Badge color="green">Active</Badge> : <Badge>Inactive</Badge>}</Td>
            </tr>
          ))}
        </Table>
        {data && <Pager {...data} onChange={setOffset} />}
      </Card>
      <NewEmployer open={open} onClose={() => setOpen(false)} onSaved={reload} />
    </>
  );
}

function NewEmployer({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ name: "", group_number: "", ein: "", state: "", industry: "" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api("/employers", { method: "POST", body: JSON.stringify({ ...f, industry: f.industry || null }) });
      onSaved();
      onClose();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  return (
    <Modal title="New employer group" open={open} onClose={onClose}>
      <form onSubmit={save} className="space-y-3">
        <Field label="Legal name"><Input value={f.name} onChange={set("name")} required /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Group number"><Input value={f.group_number} onChange={set("group_number")} placeholder="GRP-2001" required /></Field>
          <Field label="EIN"><Input value={f.ein} onChange={set("ein")} placeholder="12-3456789" required /></Field>
          <Field label="State"><Input value={f.state} onChange={set("state")} placeholder="WA" maxLength={2} required /></Field>
          <Field label="Industry"><Input value={f.industry} onChange={set("industry")} /></Field>
        </div>
        <ErrorNote message={error} />
        <div className="flex justify-end gap-2"><Button variant="secondary" type="button" onClick={onClose}>Cancel</Button><Button type="submit">Create</Button></div>
      </form>
    </Modal>
  );
}
