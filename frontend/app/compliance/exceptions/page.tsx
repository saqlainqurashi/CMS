import type { Metadata } from "next";
import { ExceptionsPage } from "@/features/compliance/exceptions-page";

export const metadata: Metadata = { title: "Exceptions register" };

export default function Page() {
  return <ExceptionsPage />;
}
