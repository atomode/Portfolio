"use client";

import { Fragment, useState } from "react";
import { Badge, Button, Card, Input, PageHeader, Pager, Table, Td, useData } from "@/components/ui";
import { api } from "@/lib/auth";
import { dateTime } from "@/lib/format";
import type { AuditEvent, Page } from "@/lib/types";

interface Verify { valid: boolean; checked: number; first_invalid_id: number | null }

const color = (a: string) =>
  a === "member.phi_view" || a.includes("reuse") || a.endsWith("failed") || a.endsWith("locked") ? "red" : a.startsWith("auth.") ? "gray" : a.startsWith("document") ? "violet" : "blue";

export default function AuditPage() {
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const [verify, setVerify] = useState<Verify | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const params = new URLSearchParams({ limit: "30", offset: String(offset) });
  if (action) params.set("action", action);
  const { data } = useData<Page<AuditEvent>>(`/audit/events?${params}`);

  return (
    <>
      <PageHeader
        title="Audit log"
        subtitle="Append-only: the database rejects UPDATE, DELETE and TRUNCATE. Each row is hash-chained to the previous one."
        actions={<Button variant="secondary" onClick={async () => setVerify(await api<Verify>("/audit/verify"))}>Verify hash chain</Button>}
      />
      {verify && (
        <div className={`mb-4 rounded-lg px-4 py-3 text-sm ${verify.valid ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-800"}`}>
          {verify.valid ? `Chain intact: ${verify.checked.toLocaleString()} events verified.` : `Tampering detected at event #${verify.first_invalid_id} (after ${verify.checked} valid events).`}
        </div>
      )}
      <Card>
        <div className="mb-4 flex flex-wrap gap-2">
          <Input className="max-w-xs" placeholder="Action, or prefix like member." value={action} onChange={(e) => { setAction(e.target.value); setOffset(0); }} />
          {["member.phi_view", "auth.", "enrollment.", "document."].map((a) => (
            <Button key={a} variant="secondary" onClick={() => { setAction(a); setOffset(0); }}>{a}</Button>
          ))}
        </div>
        <Table head={["#", "When", "Actor", "Action", "Entity", "Request", "Hash"]} empty={data?.items.length === 0}>
          {data?.items.map((e) => (
            <Fragment key={e.id}>
              <tr className="cursor-pointer hover:bg-slate-50" onClick={() => setOpen(open === e.id ? null : e.id)}>
                <Td className="tabular-nums text-slate-400">{e.id}</Td>
                <Td>{dateTime(e.occurred_at)}</Td>
                <Td>{e.actor_email ?? "—"}<div className="text-xs text-slate-400">{e.actor_role}</div></Td>
                <Td><Badge color={color(e.action)}>{e.action}</Badge></Td>
                <Td className="font-mono text-xs text-slate-500">{e.entity_type ? `${e.entity_type}/${e.entity_id?.slice(0, 8)}` : "—"}</Td>
                <Td className="font-mono text-xs text-slate-400">{e.request_id?.slice(0, 8) ?? "—"}</Td>
                <Td className="font-mono text-xs text-slate-400">{e.hash.slice(0, 10)}…</Td>
              </tr>
              {open === e.id && (
                <tr>
                  <td colSpan={7} className="bg-slate-50 px-3 py-3">
                    <pre className="overflow-x-auto text-xs text-slate-700">{JSON.stringify({ details: e.details, ip: e.ip_address, prev_hash: e.prev_hash, hash: e.hash }, null, 2)}</pre>
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </Table>
        {data && <Pager {...data} onChange={setOffset} />}
      </Card>
    </>
  );
}
