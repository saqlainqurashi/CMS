import type { Metadata } from "next";
import { RecoveryPage } from "@/features/manager/recovery-page";

export const metadata: Metadata = { title: "Recovery performance" };

export default function Page() {
  return <RecoveryPage />;
}
