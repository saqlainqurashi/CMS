import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { CaseWorkspace } from "@/features/agent/case-workspace";
import { myCases } from "@/features/agent/data";

export const metadata: Metadata = { title: "Case workspace" };

/** Only the agent's own cases are routable; they are pre-rendered at build time. */
export function generateStaticParams() {
  return myCases().map((c) => ({ id: c.id }));
}

async function CaseLoader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const item = myCases().find((c) => c.id === id);
  if (!item) notFound();
  return <CaseWorkspace item={item} />;
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense
      fallback={
        <div className="loading-state" role="status">
          Loading case…
        </div>
      }
    >
      <CaseLoader params={params} />
    </Suspense>
  );
}
