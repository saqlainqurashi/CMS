"use client";
import "@/components/workspace/workspace.css";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import {
  ChevronDown,
  ChevronRight,
  LayoutGrid,
  LockKeyhole,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { BrandLockup } from "@/components/brand/logo";
import { Avatar } from "@/components/ui/shared";
import { Dialog } from "@/components/ui/dialog";
import { signOut } from "@/components/auth/sign-out";
import { ChangePasswordDialog } from "@/components/auth/change-password-dialog";
import { icons, type IconName } from "./icons";

export type NavItem = {
  path: string;
  label: string;
  icon: IconName;
  badge?: number;
};
export type NavGroup = { title: string; items: NavItem[] };
export type WorkspaceConfig = {
  /** Route prefix, e.g. "/agent". */
  base: string;
  dataMode?: "live" | "demo";
  livePaths?: string[];
  /** Workspace title shown in the sidebar and breadcrumb. */
  name: string;
  tagline: string;
  icon: IconName;
  nav: NavGroup[];
  persona: { name: string; title: string };
  /** Visible scope chip, e.g. "Lahore Early Stage". */
  scope: { label: string; caption: string };
};

const href = (base: string, path: string) => (path ? `${base}/${path}` : base);

/**
 * Generic, responsive application shell for every role workspace. It is driven entirely by a serialisable config
 * object, so adding a role means writing a config and a layout — no new shell code.
 */
export function WorkspaceShell({
  config,
  children,
}: {
  config: WorkspaceConfig;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const live =
    config.dataMode === "live" ||
    config.livePaths?.some(
      (path) => pathname === path || pathname.startsWith(`${path}/`),
    );
  const [collapsed, setCollapsed] = useState(false);
  const [signOutError, setSignOutError] = useState<string | null>(null);
  const [mobile, setMobile] = useState(false);
  const [changePassword, setChangePassword] = useState(false);
  const allItems = config.nav.flatMap((g) => g.items);
  const isActive = (item: NavItem) =>
    item.path === ""
      ? pathname === config.base
      : pathname.startsWith(href(config.base, item.path));
  const current = allItems.find(isActive);
  const WorkspaceIcon = icons[config.icon];

  const navigation = (
    <>
      <div className="brand">
        <BrandLockup />
      </div>
      <div className="workspace-label">
        <span className="workspace-icon">
          <WorkspaceIcon size={16} />
        </span>
        <span>
          {config.name}
          <small>{config.tagline}</small>
        </span>
        <LockKeyhole size={13} />
      </div>
      <nav aria-label={config.name}>
        {config.nav.map((group) => (
          <div className="nav-group" key={group.title}>
            <div className="nav-caption">{group.title}</div>
            {group.items.map((item) => {
              const Icon = icons[item.icon];
              const active = isActive(item);
              return (
                <Link
                  key={item.path}
                  href={href(config.base, item.path)}
                  onClick={() => setMobile(false)}
                  className={`nav-link ${active ? "active" : ""}`}
                  aria-current={active ? "page" : undefined}
                  title={collapsed ? item.label : undefined}
                  prefetch={false}
                >
                  <Icon size={18} />
                  <span>{item.label}</span>
                  {item.badge ? <b>{item.badge}</b> : null}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>
      <div className="sidebar-bottom">
        <div className="boundary-label">
          <span className="online-dot" />
          <span>
            {config.scope.label}
            <small>{config.scope.caption}</small>
          </span>
        </div>
        <Link className="help-link" href="/workspaces" prefetch={false}>
          <LayoutGrid size={17} />
          <span>Switch workspace</span>
        </Link>
        {live && (
          <button
            type="button"
            className="help-link"
            onClick={async () => setSignOutError(await signOut())}
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut size={17} />
            <span>Sign out</span>
          </button>
        )}
        {signOutError && (
          <div className="field-error" role="alert">
            {signOutError}
          </div>
        )}
        <button
          className="sidebar-collapse"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {collapsed ? (
            <PanelLeftOpen size={17} />
          ) : (
            <PanelLeftClose size={17} />
          )}
          <span>Collapse sidebar</span>
        </button>
      </div>
    </>
  );

  return (
    <div className={`app-shell ${collapsed ? "is-collapsed" : ""}`}>
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>
      <aside className="sidebar">{navigation}</aside>
      <Dialog
        open={mobile}
        onOpenChange={setMobile}
        title="Navigation"
        description={`${config.name} workspace`}
      >
        <div className="mobile-nav">{navigation}</div>
      </Dialog>
      {live && (
        <ChangePasswordDialog
          open={changePassword}
          onOpenChange={setChangePassword}
        />
      )}
      <div className="app-main">
        <header className="topbar">
          <div className="breadcrumbs">
            <button
              className="icon-button mobile-toggle"
              aria-label="Open navigation"
              onClick={() => setMobile(true)}
            >
              <PanelLeftOpen size={19} />
            </button>
            <span>Workspace</span>
            <ChevronRight size={13} />
            <span>{config.name}</span>
            <ChevronRight size={13} />
            <strong>{current?.label ?? "Details"}</strong>
          </div>
          <div className="header-right">
            <span className="environment-pill">
              <span /> {live ? "Live service data" : "Demo data"}
            </span>
            <span className="header-divider" />
            <DropdownMenu.Root>
              <DropdownMenu.Trigger className="profile-button">
                <Avatar name={config.persona.name} small />
                <span>
                  {config.persona.name}
                  <small>{config.persona.title}</small>
                </span>
                <ChevronDown size={14} />
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content
                  className="dropdown-content"
                  align="end"
                  sideOffset={10}
                >
                  <DropdownMenu.Label>
                    {config.persona.title}
                  </DropdownMenu.Label>
                  <DropdownMenu.Item asChild>
                    <Link href="/workspaces">Switch workspace</Link>
                  </DropdownMenu.Item>
                  {live && (
                    <DropdownMenu.Item onSelect={() => setChangePassword(true)}>
                      Change password
                    </DropdownMenu.Item>
                  )}
                  {live && (
                    <DropdownMenu.Item
                      onSelect={async () => setSignOutError(await signOut())}
                    >
                      Sign out
                    </DropdownMenu.Item>
                  )}
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </header>
        <main id="main-content" className="main-content">
          {children}
          <footer className="app-footer">
            <span>© 2026 Collect360 · Collection Management System</span>
            <span>
              <LockKeyhole size={12} />{" "}
              {live
                ? "Connected service · IAM authorized"
                : "Fictional demo data · No backend connected"}
              <span className="footer-dot">·</span> Asia/Karachi (PKT)
            </span>
          </footer>
        </main>
      </div>
    </div>
  );
}
