import { Suspense } from "react";
import { DelinquencyDetails } from "@/features/delinquency/views";
async function Account({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <DelinquencyDetails id={id} />;
}
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<p role="status">Loading account…</p>}>
      <Account params={params} />
    </Suspense>
  );
}
