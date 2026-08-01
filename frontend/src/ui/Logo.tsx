/**
 * The console mark: a guardrail shield wrapped around a voice waveform.
 *
 * Kept in sync with `public/favicon.svg` — same geometry, so the sidebar and
 * the browser tab show the same thing. The gradient id is namespaced because a
 * page may render more than one of these.
 */
export function Logo({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      className={className}
      role="img"
      aria-label="Agent ops console"
    >
      <defs>
        <linearGradient
          id="v2v-logo-shield"
          x1="16"
          y1="3"
          x2="16"
          y2="29"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0" stopColor="#7ba4ff" />
          <stop offset="1" stopColor="#3d6fe0" />
        </linearGradient>
      </defs>

      <rect width="32" height="32" rx="7" fill="#0b0e14" />
      <path
        d="M16 4.2 L26.6 8.0 V16.3 C26.6 22.4 21.9 26.7 16 28.3 C10.1 26.7 5.4 22.4 5.4 16.3 V8.0 Z"
        fill="url(#v2v-logo-shield)"
      />
      <g fill="#0b0e14">
        <rect x="10.2" y="13.0" width="1.8" height="6.0" rx="0.9" />
        <rect x="13.4" y="10.5" width="1.8" height="11.0" rx="0.9" />
        <rect x="16.6" y="12.0" width="1.8" height="8.0" rx="0.9" />
        <rect x="19.8" y="13.75" width="1.8" height="4.5" rx="0.9" />
      </g>
    </svg>
  );
}
