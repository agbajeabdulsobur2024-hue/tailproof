export function BrandLogo({ showWordmark = true }: { showWordmark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      {/* Unboxed heavy geometric T-Proof mark */}
      <svg
        width="22"
        height="22"
        viewBox="0 0 24 24"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        {/* Top boundary beam */}
        <path
          d="M4 6.5H20"
          stroke="#111827"
          strokeWidth="2.75"
          strokeLinecap="square"
        />
        {/* Vertical ledger stem + crisp cobalt proof vector */}
        <path
          d="M12 6.5V16.5L15 19L20.5 12.5"
          stroke="#1D4ED8"
          strokeWidth="2.75"
          strokeLinecap="square"
          strokeLinejoin="miter"
        />
      </svg>

      {showWordmark && (
        <span className="font-sans text-[15px] font-bold tracking-[0.075em] text-ink uppercase">
          TAILPROOF<span className="text-accent">.</span>
        </span>
      )}
    </span>
  );
}
