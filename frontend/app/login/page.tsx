"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Fingerprint,
  KeyRound,
  LoaderCircle,
  LockKeyhole,
  ShieldCheck,
  UserRound,
  AlertCircle,
  Layers3,
  ArrowUpRight,
} from "lucide-react";
import { LogoMark } from "@/components/brand/logo";

export default function LoginPage() {
  const router = useRouter();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Read the date after mount: `new Date()` during render is rejected at prerender.
  const [year, setYear] = useState<number | null>(null);

  useEffect(() => {
    setYear(new Date().getFullYear());
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    setBusy(true);
    setError("");

    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({
          username: username.trim(),
          password,
        }),
      });

      if (response.ok) {
        router.replace("/"); // the home page sends each role to its own workspace
        router.refresh();
        return;
      }

      const data = await response.json().catch(() => null);

      if (response.status === 429) {
        setError("Too many sign-in attempts. Please try again later.");
      } else {
        setError(
          data?.message || "Unable to sign in. Please check your credentials.",
        );
      }
    } catch {
      setError(
        "Unable to connect to the authentication service. Please try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="min-h-screen bg-[#f6f8fc] lg:grid lg:grid-cols-[1fr_1fr]">
      {/* LEFT: BRAND PANEL */}
      <aside
        className="relative hidden min-h-screen flex-col overflow-hidden p-10 text-white lg:flex xl:p-14"
        style={{
          background:
            "linear-gradient(145deg, #102659 0%, #1b3b8f 55%, #102454 100%)",
        }}
      >
        {/* Decorative background */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 overflow-hidden"
        >
          <div className="absolute -right-48 -top-52 h-[580px] w-[580px] rounded-full border border-white/10" />
          <div className="absolute -right-24 -top-28 h-[400px] w-[400px] rounded-full border border-white/10" />
          <div className="absolute right-6 top-12 h-[240px] w-[240px] rounded-full bg-white/5 blur-3xl" />
          <div className="absolute -bottom-52 -left-44 h-[520px] w-[520px] rounded-full border border-white/10" />
          <div className="absolute bottom-0 right-0 h-64 w-64 rounded-full bg-[#f07e2e]/10 blur-3xl" />
        </div>

        {/* Brand */}
        <div className="relative z-10 flex items-center gap-3">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-white shadow-lg shadow-black/10">
            <LogoMark size={44} />
          </div>

          <div>
            <div className="text-[25px] font-extrabold tracking-tight">
              Collect
              <span className="text-[#ff9b52]">360</span>
            </div>
            <div className="text-[10px] font-semibold uppercase tracking-[0.24em] text-blue-100/75">
              Banking Operations
            </div>
          </div>
        </div>

        {/* Hero */}
        <div className="relative z-10 my-auto max-w-[550px] py-16">
          <div className="mb-8 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-4 py-2 text-[11px] font-semibold tracking-wide text-blue-50 backdrop-blur-sm">
            <span className="h-2 w-2 rounded-full bg-[#ff9b52]" />
            COLLECTION MANAGEMENT SYSTEM
          </div>

          <h2 className="text-[clamp(38px,3.5vw,58px)] font-bold leading-[1.14] tracking-[-0.045em] text-white">
            Smarter collections.
            <br />
            <span className="text-[#ffac6d]">Better outcomes.</span>
          </h2>

          <p className="mt-6 max-w-[430px] text-[15px] leading-7 text-blue-100/80">
            One connected workspace to manage delinquency, streamline collection
            workflows, and deliver better operational visibility.
          </p>

          {/* Feature highlights */}
          <div className="mt-12 grid max-w-[460px] gap-4">
            <div className="flex items-center gap-4 rounded-2xl border border-white/10 bg-white/[0.07] px-5 py-4 backdrop-blur-sm">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white/10">
                <Layers3 size={21} className="text-[#ffac6d]" />
              </div>
              <div>
                <h3 className="text-[14px] font-semibold text-white">
                  Unified case management
                </h3>
                <p className="mt-1 text-[12px] text-blue-100/70">
                  Manage assignments, follow-ups, and resolutions.
                </p>
              </div>
              <ArrowUpRight size={17} className="ml-auto text-blue-200/60" />
            </div>

            <div className="flex items-center gap-4 rounded-2xl border border-white/10 bg-white/[0.07] px-5 py-4 backdrop-blur-sm">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white/10">
                <ShieldCheck size={21} className="text-[#ffac6d]" />
              </div>
              <div>
                <h3 className="text-[14px] font-semibold text-white">
                  Role-based access
                </h3>
                <p className="mt-1 text-[12px] text-blue-100/70">
                  Access controlled through the IAM service.
                </p>
              </div>
              <ArrowUpRight size={17} className="ml-auto text-blue-200/60" />
            </div>
          </div>
        </div>

        {/* Left footer */}
        <div className="relative z-10 flex items-center justify-between border-t border-white/15 pt-6">
          <div className="flex items-center gap-2 text-[12px] text-blue-100/65">
            <LockKeyhole size={14} />
            Authorized personnel only
          </div>

          <span className="text-[11px] font-medium tracking-widest text-blue-100/50">
            COLLECT360
          </span>
        </div>
      </aside>

      {/* RIGHT: LOGIN PANEL */}
      <section className="relative flex min-h-screen flex-col px-5 py-7 sm:px-10 lg:px-12 xl:px-20">
        {/* Top header */}
        <div className="flex items-center justify-between">
          {/* Mobile branding */}
          <div className="flex items-center gap-2.5 lg:invisible">
            <LogoMark size={38} />
            <div className="text-[20px] font-extrabold tracking-tight text-[#1b3b8f]">
              Collect
              <span className="text-[#f07e2e]">360</span>
            </div>
          </div>

          <div className="ml-auto flex items-center gap-2 rounded-full border border-[#e0e7f0] bg-white px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.1em] text-slate-500">
            <span className="h-1.5 w-1.5 rounded-full bg-[#1b3b8f]" />
            Internal Access
          </div>
        </div>

        {/* Login container */}
        <div className="mx-auto flex w-full max-w-[440px] flex-1 flex-col justify-center py-12">
          {/* Login icon */}
          <div className="mb-8 flex h-16 w-16 items-center justify-center rounded-[20px] border border-[#dce6f6] bg-[#edf2fb] text-[#1b3b8f] shadow-sm">
            <Fingerprint size={31} strokeWidth={1.7} />
          </div>

          {/* Heading */}
          <div className="mb-9">
            <p className="mb-3 text-[11px] font-bold uppercase tracking-[0.19em] text-[#e17a35]">
              Welcome back
            </p>

            <h1 className="text-[36px] font-bold leading-tight tracking-[-0.05em] text-[#142b55] sm:text-[40px]">
              Sign in to your
              <br />
              workspace
            </h1>

            <p className="mt-4 text-[14px] leading-6 text-slate-500">
              Enter your IAM credentials to access the Collection Management
              System.
            </p>
          </div>

          {/* Login form */}
          <form onSubmit={submit} className="space-y-6">
            {/* Username */}
            <div>
              <label
                htmlFor="username"
                className="mb-2.5 block text-[13px] font-semibold text-[#243650]"
              >
                Username
              </label>

              <div className="group relative">
                <UserRound
                  size={19}
                  strokeWidth={1.8}
                  className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-slate-400 transition-colors group-focus-within:text-[#1b3b8f]"
                />

                <input
                  id="username"
                  name="username"
                  type="text"
                  value={username}
                  onChange={(e) => {
                    setUsername(e.target.value);
                    if (error) setError("");
                  }}
                  placeholder="Enter your username"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoFocus
                  required
                  disabled={busy}
                  className="!h-[54px] !w-full !rounded-xl !border !border-[#dce3ed] !bg-white !py-3 !pl-12 !pr-4 text-[14px] text-[#243650] shadow-sm outline-none transition-all placeholder:text-slate-400 focus:!border-[#1b3b8f] focus:!ring-4 focus:!ring-blue-100/70 disabled:bg-slate-50"
                />
              </div>
            </div>

            {/* Password */}
            <div>
              <div className="mb-2.5 flex items-center justify-between">
                <label
                  htmlFor="password"
                  className="text-[13px] font-semibold text-[#243650]"
                >
                  Password
                </label>
                <span className="text-[11px] text-slate-400">
                  Case sensitive
                </span>
              </div>

              <div className="group relative">
                <KeyRound
                  size={19}
                  strokeWidth={1.8}
                  className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-slate-400 transition-colors group-focus-within:text-[#1b3b8f]"
                />

                <input
                  id="password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (error) setError("");
                  }}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  required
                  disabled={busy}
                  className="!h-[54px] !w-full !rounded-xl !border !border-[#dce3ed] !bg-white !py-3 !pl-12 !pr-12 text-[14px] text-[#243650] shadow-sm outline-none transition-all placeholder:text-slate-400 focus:!border-[#1b3b8f] focus:!ring-4 focus:!ring-blue-100/70 disabled:bg-slate-50"
                />

                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-3 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-slate-400 transition-colors hover:bg-slate-100 hover:text-[#1b3b8f] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1b3b8f]"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff size={19} /> : <Eye size={19} />}
                </button>
              </div>
            </div>

            {/* Error */}
            {error && (
              <div
                role="alert"
                className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3.5 text-[13px] leading-5 text-red-700"
              >
                <AlertCircle size={19} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {/* Submit */}

            <button
              type="submit"
              disabled={busy || !username.trim() || !password}
              style={{
                backgroundColor:
                  busy || !username.trim() || !password ? "#dce5f3" : "#1b3b8f",
                color:
                  busy || !username.trim() || !password ? "#405579" : "#ffffff",
                opacity: 1,
                boxShadow:
                  busy || !username.trim() || !password
                    ? "none"
                    : "0 8px 24px rgba(27, 59, 143, 0.20)",
              }}
              className="group flex h-[54px] w-full items-center justify-center gap-3 rounded-xl px-5 text-[14px] font-semibold transition-all duration-200 hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1b3b8f] disabled:cursor-not-allowed"
            >
              {busy ? (
                <>
                  <LoaderCircle size={19} className="animate-spin" />
                  Signing in...
                </>
              ) : (
                <>
                  Sign in to workspace
                  <ArrowRight
                    size={19}
                    className="transition-transform group-hover:translate-x-1"
                  />
                </>
              )}
            </button>
          </form>

          {/* Security note */}
          <div className="mt-8 rounded-xl border border-[#e1e8f2] bg-[#f0f4fa]/70 p-4">
            <div className="flex items-start gap-3">
              <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-[#1b3b8f]">
                <ShieldCheck size={18} />
              </div>

              <div>
                <p className="text-[12px] font-semibold text-[#233a5d]">
                  Protected workspace
                </p>
                <p className="mt-1 text-[12px] leading-5 text-slate-500">
                  Access is governed by your IAM permissions and assigned
                  organizational scope.
                </p>
              </div>
            </div>
          </div>

          {/* Help */}
          <div className="mt-7 flex items-center justify-center gap-2 text-[12px] text-slate-500">
            <CheckCircle2 size={15} className="text-[#1b3b8f]" />
            <span>Need access assistance? Contact your IAM administrator.</span>
          </div>
        </div>

        {/* Footer */}
        <footer className="mx-auto flex w-full max-w-[440px] flex-wrap items-center justify-between gap-3 border-t border-[#e2e8f1] pt-6 text-[11px] text-slate-400">
          <span>© {year ?? ""} Collect360</span>
          <span>Collection Management System</span>
        </footer>
      </section>
    </main>
  );
}
