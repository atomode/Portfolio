"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, Modal, PageHeader, Select, Table, Td, planColor, useData } from "@/components/ui";
import { api, apiFetch, useAuth } from "@/lib/auth";
import { date, money, titleCase } from "@/lib/format";
import { TIER_LABEL, type DocumentMeta, type Employer, type Enrollment, type Member, type MemberPHI, type Page, type Plan, type Tier } from "@/lib/types";

export default function MemberDetail() {
  const { id } = useParams<{ id: string }>();
  const { can } = useAuth();
  const { data: m, error } = useData<Member>(`/members/${id}`);
  const { data: employer } = useData<Employer>(m ? `/employers/${m.employer_id}` : null);
  const { data: deps } = useData<Member[]>(m?.relationship_to_subscriber === "self" ? `/members/${id}/dependents` : null);
  const { data: enrollments, reload: reloadEnr } = useData<Page<Enrollment>>(`/enrollments?member_id=${id}`);
  const { data: docs, reload: reloadDocs } = useData<DocumentMeta[]>(`/members/${id}/documents`);
  const [phi, setPhi] = useState<MemberPHI | null>(null);
  const [revealOpen, setRevealOpen] = useState(false);

  if (error) return <p className="text-sm text-rose-600">{error}</p>;
  if (!m) return null;
  const isSubscriber = m.relationship_to_subscriber === "self";

  return (
    <>
      <PageHeader
        title={`${m.first_name} ${m.last_name}`}
        subtitle={<>{isSubscriber ? "Employee" : titleCase(m.relationship_to_subscriber)} at <Link className="text-teal-700 hover:underline" href={`/employers/${m.employer_id}`}>{employer?.name ?? "…"}</Link>{!isSubscriber && m.subscriber_id && <> · <Link className="text-teal-700 hover:underline" href={`/members/${m.subscriber_id}`}>view subscriber</Link></>}</>}
      />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Protected health information" actions={phi ? <Badge color="red">Unmasked · audited</Badge> : <Badge color="green">Masked</Badge>}>
          <dl className="space-y-3 text-sm">
            <Row label="SSN" value={<span className="font-mono">{phi?.ssn ?? m.ssn_masked}</span>} />
            <Row label="Date of birth" value={phi ? date(phi.date_of_birth) : "••••••••"} />
            <Row label="Email" value={phi ? phi.email ?? "—" : "••••••••"} />
            <Row label="Phone" value={phi ? phi.phone ?? "—" : "••••••••"} />
            <Row label="Address" value={phi ? phi.address ?? "—" : "••••••••"} />
            {isSubscriber && <Row label="Employee #" value={<span className="font-mono">{m.employee_number}</span>} />}
            {isSubscriber && <Row label="Hire date" value={date(m.hire_date)} />}
          </dl>
          <div className="mt-4">
            {phi ? (
              <Button variant="secondary" onClick={() => setPhi(null)}>Mask again</Button>
            ) : can("phi:reveal") ? (
              <Button variant="secondary" onClick={() => setRevealOpen(true)}>Reveal PHI…</Button>
            ) : (
              <p className="text-xs text-slate-400">Your role cannot unmask PHI.</p>
            )}
          </div>
        </Card>

        <Card title="Coverage" className="lg:col-span-2" actions={isSubscriber && can("enrollments:write") && <EnrollButton member={m} onDone={reloadEnr} />}>
          <Table head={["Plan", "Coverage dates", "Status", "Premium / mo", ""]} empty={enrollments?.items.length === 0}>
            {enrollments?.items.map((e) => (
              <tr key={e.id}>
                <Td><Badge color={planColor(e.plan_type)}>{e.plan_type}</Badge> <span className="ml-1">{e.plan_name}</span><div className="mt-0.5 text-xs text-slate-400">{TIER_LABEL[e.coverage_tier]}</div></Td>
                <Td>{date(e.effective_date)} – {e.termination_date ? date(e.termination_date) : "ongoing"}</Td>
                <Td>{e.status === "active" ? <Badge color="green">Active</Badge> : <Badge>Terminated</Badge>}</Td>
                <Td className="tabular-nums">{e.monthly_premium ? <>{money(e.monthly_premium)} <div className="text-xs text-slate-400">employee pays {money(e.employee_monthly)}</div></> : <span className="text-xs text-slate-400">via subscriber</span>}</Td>
                <Td>{e.status === "active" && can("enrollments:write") && isSubscriber && <TerminateButton enrollment={e} onDone={reloadEnr} />}</Td>
              </tr>
            ))}
          </Table>
        </Card>

        {isSubscriber && (
          <Card title={`Dependents (${deps?.length ?? 0})`}>
            <ul className="divide-y divide-slate-100 text-sm">
              {deps?.map((d) => (
                <li key={d.id} className="flex items-center justify-between py-2">
                  <Link className="text-teal-700 hover:underline" href={`/members/${d.id}`}>{d.first_name} {d.last_name}</Link>
                  <Badge>{titleCase(d.relationship_to_subscriber)}</Badge>
                </li>
              ))}
              {deps?.length === 0 && <li className="py-2 text-slate-400">No dependents on file.</li>}
            </ul>
          </Card>
        )}

        <Card title="Documents" className={isSubscriber ? "lg:col-span-2" : "lg:col-span-3"} actions={can("documents:write") && <UploadButton memberId={m.id} onDone={reloadDocs} />}>
          <Table head={["File", "Type", "Size", "Uploaded", ""]} empty={docs?.length === 0}>
            {docs?.map((d) => (
              <tr key={d.id}>
                <Td className="font-medium">{d.filename}</Td>
                <Td>{titleCase(d.document_type)}</Td>
                <Td className="tabular-nums">{(d.size_bytes / 1024).toFixed(1)} KB</Td>
                <Td>{date(d.uploaded_at)}</Td>
                <Td>{can("documents:read") && <button className="text-xs text-teal-700 hover:underline" onClick={() => download(m.id, d)}>Download</button>}</Td>
              </tr>
            ))}
          </Table>
          <p className="mt-2 text-xs text-slate-400">Stored in object storage (MinIO). Downloads stream through the API so each one is authorized and audited.</p>
        </Card>
      </div>
      <RevealModal open={revealOpen} memberId={m.id} onClose={() => setRevealOpen(false)} onRevealed={setPhi} />
    </>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-right text-slate-900">{value}</dd>
    </div>
  );
}

async function download(memberId: string, d: DocumentMeta) {
  const res = await apiFetch(`/members/${memberId}/documents/${d.id}/download`);
  if (!res.ok) return alert("Download failed");
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: d.filename });
  a.click();
  URL.revokeObjectURL(url);
}

function RevealModal({ open, memberId, onClose, onRevealed }: { open: boolean; memberId: string; onClose: () => void; onRevealed: (p: MemberPHI) => void }) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      onRevealed(await api<MemberPHI>(`/members/${memberId}/phi?reason=${encodeURIComponent(reason)}`));
      setReason("");
      onClose();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  return (
    <Modal title="Reveal protected health information" open={open} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <p className="text-sm text-slate-600">This access is recorded in the immutable audit log with your name, the time and the reason below.</p>
        <Field label="Business reason"><Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Member called to verify ID card" required minLength={3} /></Field>
        <ErrorNote message={error} />
        <div className="flex justify-end gap-2"><Button variant="secondary" type="button" onClick={onClose}>Cancel</Button><Button type="submit">Reveal</Button></div>
      </form>
    </Modal>
  );
}

function EnrollButton({ member, onDone }: { member: Member; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const { data: plans } = useData<Page<Plan>>(open ? `/plans?employer_id=${member.employer_id}` : null);
  const [planId, setPlanId] = useState("");
  const [tier, setTier] = useState<Tier>("employee_only");
  const [eff, setEff] = useState("2026-01-01");
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api("/enrollments", { method: "POST", body: JSON.stringify({ member_id: member.id, plan_id: planId, coverage_tier: tier, effective_date: eff }) });
      setOpen(false);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  return (
    <>
      <Button onClick={() => setOpen(true)}>Enroll</Button>
      <Modal title={`Enroll ${member.first_name} ${member.last_name}`} open={open} onClose={() => setOpen(false)}>
        <form onSubmit={submit} className="space-y-3">
          <Field label="Plan">
            <Select className="w-full" value={planId} onChange={(e) => setPlanId(e.target.value)} required>
              <option value="">Select a plan…</option>
              {plans?.items.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.plan_type})</option>)}
            </Select>
          </Field>
          <Field label="Coverage tier">
            <Select className="w-full" value={tier} onChange={(e) => setTier(e.target.value as Tier)}>
              {Object.entries(TIER_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          </Field>
          <Field label="Effective date"><Input type="date" value={eff} onChange={(e) => setEff(e.target.value)} required /></Field>
          <ErrorNote message={error} />
          <div className="flex justify-end gap-2"><Button variant="secondary" type="button" onClick={() => setOpen(false)}>Cancel</Button><Button type="submit">Enroll</Button></div>
        </form>
      </Modal>
    </>
  );
}

function TerminateButton({ enrollment, onDone }: { enrollment: Enrollment; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/enrollments/${enrollment.id}/terminate`, { method: "POST", body: JSON.stringify({ termination_date: d, reason }) });
      setOpen(false);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  return (
    <>
      <button className="text-xs text-rose-700 hover:underline" onClick={() => setOpen(true)}>Terminate</button>
      <Modal title={`Terminate ${enrollment.plan_name}`} open={open} onClose={() => setOpen(false)}>
        <form onSubmit={submit} className="space-y-3">
          <p className="text-sm text-slate-600">Dependents enrolled under this subscriber in the same plan are terminated too.</p>
          <Field label="Last day of coverage"><Input type="date" value={d} onChange={(e) => setD(e.target.value)} required /></Field>
          <Field label="Reason"><Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Employment ended" required /></Field>
          <ErrorNote message={error} />
          <div className="flex justify-end gap-2"><Button variant="secondary" type="button" onClick={() => setOpen(false)}>Cancel</Button><Button variant="danger" type="submit">Terminate</Button></div>
        </form>
      </Modal>
    </>
  );
}

function UploadButton({ memberId, onDone }: { memberId: string; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function onChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    body.append("document_type", "enrollment_form");
    try {
      await api(`/members/${memberId}/documents`, { method: "POST", body });
      setError(null);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
    e.target.value = "";
  }
  return (
    <span className="flex items-center gap-2">
      {error && <span className="text-xs text-rose-600">{error}</span>}
      <label className="cursor-pointer rounded-lg bg-white px-3 py-1.5 text-sm font-medium text-slate-700 shadow-sm ring-1 ring-inset ring-slate-300 hover:bg-slate-50">
        Upload<input type="file" accept="application/pdf,image/png,image/jpeg" className="hidden" onChange={onChange} />
      </label>
    </span>
  );
}
