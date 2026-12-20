import type { ReactNode } from "react";
import { createClient } from "@/lib/supabase/server";
import Header from "@/components/Header";
import FooterNav from "@/components/FooterNav";

export const CONTACT_EMAIL = "alessioyu@gmail.com";

export function ContactLink() {
  return (
    <a href={`mailto:${CONTACT_EMAIL}`} className="text-herald-accent hover:underline">
      {CONTACT_EMAIL}
    </a>
  );
}

export function LegalSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="bg-white/[0.88] rounded-herald shadow-herald-card p-6 flex flex-col gap-3 text-sm text-herald-muted-hard font-light leading-relaxed">
      <h2 className="text-[1.3rem] text-herald-text">{title}</h2>
      {children}
    </section>
  );
}

export default async function LegalPage({
  title,
  lastUpdated,
  children,
}: {
  title: string;
  lastUpdated: string;
  children: ReactNode;
}) {
  const supabase = await createClient();
  const { data: { session } } = await supabase.auth.getSession();

  return (
    <main className="min-h-screen bg-herald-bg pb-24">
      <Header title={title} />

      <div className="max-w-2xl mx-auto px-6 py-10 flex flex-col gap-6 animate-section-in">
        <div>
          <h1 className="text-[1.8rem] text-herald-text">{title}</h1>
          <p className="text-sm text-herald-muted mt-1">Last updated: {lastUpdated}</p>
        </div>
        {children}
      </div>
      <FooterNav user={session?.user ?? null} />
    </main>
  );
}
