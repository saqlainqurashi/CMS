import { policies, type Policy } from "@/lib/demo/policies";

/** The logged-in demo approver. Policies they authored cannot be approved by them (maker–checker). */
export const APPROVER = "Imran Saeed";

export const pendingPolicies = (): Policy[] =>
  policies.filter((p) => p.status === "Pending approval");
export const isOwnPolicy = (p: Policy) => p.author === APPROVER;
