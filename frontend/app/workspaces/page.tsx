import type { Metadata } from "next";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import "@/components/workspace/workspace.css";
import { BrandLockup } from "@/components/brand/logo";
import { icons } from "@/components/layout/icons";
import { workspaces } from "@/features/workspaces/registry";

export const metadata: Metadata = { title: "Workspaces" };

export default function WorkspacesPage() {
  return (
    <main className="ws-launcher" id="main-content">
      <div
        className="brand"
        style={{ padding: 0, height: "auto", marginBottom: 28 }}
      >
        <BrandLockup />
      </div>
      <div className="eyebrow">COLLECT360 · CMS</div>
      <h1>Choose a workspace</h1>
      <p className="ws-muted" style={{ marginTop: 8 }}>
        One workspace per CMS role. This preview uses fictional demo data only;
        sign-in and role routing arrive with the backend.
      </p>
      <div className="ws-launcher-grid">
        {workspaces.map((w) => {
          const Icon = icons[w.icon];
          return (
            <Link
              key={w.key}
              href={w.href}
              className="ws-role-card"
              prefetch={false}
            >
              <h2>
                <span className="role-icon">
                  <Icon size={17} />
                </span>
                {w.name}
                <ArrowUpRight
                  size={15}
                  style={{ marginLeft: "auto" }}
                  aria-hidden
                />
              </h2>
              <p>{w.description}</p>
            </Link>
          );
        })}
      </div>
    </main>
  );
}
