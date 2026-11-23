import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { pendingPolicies } from "@/features/policy-approver/data";
import { ReviewDetail } from "@/features/policy-approver/review-detail";

export const metadata: Metadata = { title: "Policy review" };

export function generateStaticParams() {
  return pendingPolicies().map((p) => ({ id: p.id }));
}

async function ReviewLoader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const policy = pendingPolicies().find((p) => p.id === id);
  if (!policy) notFound();
  return <ReviewDetail policy={policy} />;
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense
      fallback={
        <div className="loading-state" role="status">
          Loading review…
        </div>
      }
    >
      <ReviewLoader params={params} />
    </Suspense>
  );
}
