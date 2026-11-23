import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { PolicyEditor } from "@/features/policy-admin/policy-editor";
import { policies, policyById } from "@/lib/demo/policies";

export const metadata: Metadata = { title: "Policy editor" };

export function generateStaticParams() {
  return policies.map((p) => ({ id: p.id }));
}

async function PolicyLoader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const policy = policyById(id);
  if (!policy) notFound();
  return <PolicyEditor policy={policy} />;
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense
      fallback={
        <div className="loading-state" role="status">
          Loading policy…
        </div>
      }
    >
      <PolicyLoader params={params} />
    </Suspense>
  );
}
