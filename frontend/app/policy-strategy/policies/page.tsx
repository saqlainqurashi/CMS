import type { Metadata } from "next";
import { Suspense } from "react";
import { PoliciesPage } from "@/features/policy-strategy/policies-page";

export const metadata: Metadata = { title: "Policies" };
export default function Page() {
  return (
    <Suspense
      fallback={
        <div className="loading-state" role="status">
          Loading policies…
        </div>
      }
    >
      <PoliciesPage />
    </Suspense>
  );
}
