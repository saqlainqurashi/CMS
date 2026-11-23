import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { initialRequests } from "@/features/hardship/data";
import { RequestReview } from "@/features/hardship/request-review";

export const metadata: Metadata = { title: "Request review" };

export function generateStaticParams() {
  return initialRequests().map((r) => ({ id: r.id }));
}

async function RequestLoader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const request = initialRequests().find((r) => r.id === id);
  if (!request) notFound();
  return <RequestReview request={request} />;
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense
      fallback={
        <div className="loading-state" role="status">
          Loading request…
        </div>
      }
    >
      <RequestLoader params={params} />
    </Suspense>
  );
}
