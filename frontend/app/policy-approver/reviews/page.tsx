import type { Metadata } from "next";
import { ReviewsPage } from "@/features/policy-approver/reviews-page";

export const metadata: Metadata = { title: "Review queue" };

export default function Page() {
  return <ReviewsPage />;
}
