"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";
import { ROLE_LABEL } from "@/lib/types";

const NAV = [
  { href: "/", label: "Dashboard", perm: "enrollments:read" },
  { href: "/employers", label: "Employers", perm: "employers:read" },
  { href: "/members", label: "Members", perm: "members:read" },
  { href: "/enrollments", label: "Enrollments", perm: "enrollments:read" },
  { href: "/audit", label: "Audit log", perm: "audit:read" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, can, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const isLogin = pathname === "/login";

  useEffect(() => {
    if (!loading && !user && !isLogin) router.replace("/login");
  }, [loading, user, isLogin, router]);

  if (isLogin) return <>{children}</>;
  if (loading || !user) return <div className="p-10 text-sm text-slate-400">Loading…</div>;

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-60 shrink-0 flex-col bg-slate-900 text-slate-300">
        <div className="px-5 py-5">
          <div className="text-base font-semibold text-white">Benefits Admin</div>
          <div className="text-xs text-slate-400">Healthcare TPA Platform</div>
        </div>
        <nav className="flex-1 space-y-0.5 px-3">
          {NAV.filter((n) => can(n.perm)).map((n) => {
            const active = n.href === "/" ? pathname === "/" : pathname.startsWith(n.href);
            return (
              <Link key={n.href} href={n.href} className={`block rounded-lg px-3 py-2 text-sm ${active ? "bg-slate-800 text-white" : "hover:bg-slate-800/60 hover:text-white"}`}>
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-slate-800 px-5 py-4 text-xs">
          <div className="font-medium text-slate-200">{user.full_name}</div>
          <div className="text-slate-400">{ROLE_LABEL[user.role]}</div>
          <button onClick={logout} className="mt-2 text-teal-400 hover:text-teal-300">Sign out</button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 bg-slate-50">
        <div className="border-b border-amber-200 bg-amber-50 px-8 py-1.5 text-xs text-amber-800">Demo environment. All people, SSNs and employers are synthetic.</div>
        <div className="mx-auto max-w-7xl px-8 py-8">{children}</div>
      </main>
    </div>
  );
}
