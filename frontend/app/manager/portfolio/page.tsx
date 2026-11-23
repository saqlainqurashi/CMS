import type { Metadata } from "next";
import { PortfolioPage } from "@/features/manager/portfolio-page";

export const metadata: Metadata = { title: "Overdue portfolio" };

export default function Page() {
  return <PortfolioPage />;
}
