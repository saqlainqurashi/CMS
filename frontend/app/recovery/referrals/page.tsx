import type { Metadata } from "next";
import { ReferralsPage } from "@/features/recovery/referrals-page";

export const metadata: Metadata = { title: "Referral queue" };

export default function Page() {
  return <ReferralsPage />;
}
