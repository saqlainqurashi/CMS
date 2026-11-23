import { useId } from "react";

/**
 * Collect360 brand mark: a circular "collect" arrow (navy fading to orange) around a bank building with a
 * confirmation badge. Pure SVG, no client JavaScript. Colours come from the --logo-* tokens in globals.css.
 */
export function LogoMark({ size = 40 }: { size?: number }) {
  const gradient = useId();
  return (
    <svg
      className="logo-mark"
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role="img"
      aria-label="Collect360"
    >
      <defs>
        <linearGradient
          id={gradient}
          gradientUnits="userSpaceOnUse"
          x1="8"
          y1="36"
          x2="34"
          y2="58"
        >
          <stop offset="0" stopColor="var(--logo-navy)" />
          <stop offset="0.7" stopColor="var(--logo-orange)" />
        </linearGradient>
      </defs>
      {/* circular arrow */}
      <path
        d="M8.82 38.21A24 24 0 0 0 45.77 51.66"
        fill="none"
        stroke={`url(#${gradient})`}
        strokeWidth="7"
      />
      <path
        d="M8.82 38.21A24 24 0 0 1 53.75 21.86"
        fill="none"
        stroke="var(--logo-navy)"
        strokeWidth="7"
      />
      <polygon
        points="58.82,32.73 61,18.48 46.5,25.24"
        fill="var(--logo-navy)"
      />
      {/* bank building */}
      <g fill="var(--logo-navy)">
        <polygon points="32,17.5 44.5,24.5 19.5,24.5" />
        <rect x="20" y="26" width="24" height="2.6" rx="0.6" />
        <rect x="22.2" y="30.4" width="3.6" height="10.6" rx="0.5" />
        <rect x="30.2" y="30.4" width="3.6" height="10.6" rx="0.5" />
        <rect x="38.2" y="30.4" width="3.6" height="10.6" rx="0.5" />
        <rect x="19" y="43" width="26" height="3.2" rx="0.8" />
      </g>
      {/* confirmation badge */}
      <circle
        cx="47.5"
        cy="43.5"
        r="7.2"
        fill="var(--logo-orange)"
        stroke="#fff"
        strokeWidth="2.4"
      />
      <path
        d="M44 43.6l2.6 2.7 4.8-5.5"
        fill="none"
        stroke="#fff"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** Mark + wordmark, laid out for the sidebar `.brand` row (the text block hides when the sidebar collapses). */
export function BrandLockup({
  tagline = "BANKING OPERATIONS",
}: {
  tagline?: string;
}) {
  return (
    <>
      <LogoMark size={40} />
      <div>
        <strong>
          Collect<span className="logo-360">360</span>
        </strong>
        <small>{tagline}</small>
      </div>
    </>
  );
}
