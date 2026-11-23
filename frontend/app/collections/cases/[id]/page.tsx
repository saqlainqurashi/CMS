import type { Metadata } from "next";
import { Suspense } from "react";
import { CaseDetailView } from "@/features/collections/case-detail";

export const metadata: Metadata = { title: "Case" };

async function Loader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CaseDetailView id={id} />;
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
      <Loader params={params} />
    </Suspense>
  );
}
