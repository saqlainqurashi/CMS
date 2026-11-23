import type { Metadata } from "next";
import { CollateralPage } from "@/features/recovery/collateral-page";

export const metadata: Metadata = { title: "Collateral recovery" };

export default function Page() {
  return <CollateralPage />;
}
