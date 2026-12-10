"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { useAuth } from "@/lib/auth";

const DEMO = [
  ["admin@demo.tpa", "Administrator"],
  ["specialist@demo.tpa", "Enrollment specialist"],
  ["hr@harborview.demo", "Employer HR (Harborview only)"],
  ["auditor@demo.tpa", "Auditor (read-only)"],
];

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("admin@demo.tpa");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      router.replace("/");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-900 p-6">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <div className="text-xl font-semibold text-white">Benefits Admin</div>
          <div className="text-sm text-slate-400">Healthcare TPA Platform</div>
        </div>
        <form onSubmit={submit} className="space-y-4 rounded-xl bg-white p-6 shadow-xl">
          <Field label="Email">
            <Input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </Field>
          <Field label="Password">
            <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </Field>
          <ErrorNote message={error} />
          <Button type="submit" disabled={busy} className="w-full justify-center py-2">
            {busy ? "Signing in…" : "Sign in"}
          </Button>
        </form>
        <div className="mt-4 rounded-xl bg-slate-800/60 p-4 text-xs text-slate-300">
          <div className="mb-2 font-medium text-slate-200">Demo accounts (password: Demo-Password-2026!)</div>
          <ul className="space-y-1">
            {DEMO.map(([e, label]) => (
              <li key={e}>
                <button type="button" className="text-teal-300 hover:underline" onClick={() => setEmail(e)}>{e}</button>
                <span className="text-slate-400"> · {label}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
