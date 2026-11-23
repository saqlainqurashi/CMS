import type { Metadata } from "next";
import { TeamsPage } from "@/features/manager/teams-page";

export const metadata: Metadata = { title: "Supervisors & teams" };

export default function Page() {
  return <TeamsPage />;
}
