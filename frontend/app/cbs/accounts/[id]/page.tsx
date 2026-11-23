import { Suspense } from "react";
import { RepaymentSimulator } from "@/features/simulator/repayment";

export const metadata = { title: "Repayment simulator" };

async function Loader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <RepaymentSimulator id={id} />;
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense
      fallback={
        <div className="loading-state" role="status">
          Loading account…
        </div>
      }
    >
      <Loader params={params} />
    </Suspense>
  );
}
