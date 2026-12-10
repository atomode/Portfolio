import type { Metadata } from "next";
import { Suspense } from "react";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { AppShell } from "@/components/shell";

export const metadata: Metadata = {
  title: "Benefits Admin · Healthcare TPA Platform",
  description: "Employers, plans, members and enrollments for a benefits administrator (synthetic demo data).",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-slate-50 font-sans text-slate-900">
        <AuthProvider>
          <Suspense fallback={<div className="p-10 text-sm text-slate-400">Loading…</div>}>
            <AppShell>{children}</AppShell>
          </Suspense>
        </AuthProvider>
      </body>
    </html>
  );
}
