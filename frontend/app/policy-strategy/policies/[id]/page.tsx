import type { Metadata } from "next";
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { PolicyDetail } from "@/features/policy-strategy/policy-detail";

export const metadata: Metadata = { title: "Policy" };
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

async function Loader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  return <PolicyDetail id={id} />;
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
      <Loader params={params} />
    </Suspense>
  );
}
