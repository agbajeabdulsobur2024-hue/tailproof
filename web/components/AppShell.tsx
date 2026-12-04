"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { DEMO_MINT } from "@/components/MintForm";
import { isStoreUnavailableError, startInvestigation } from "@/lib/api";
import { validateMint } from "@/lib/format";

/**
 * Terminal command bar (terminal.html §3.1, §3.2; D-33 condition 2).
 *
 * The navigation IS the command bar: TAILPROOF> + input + <GO> +
 * function codes + investigation id + time-only clock. No sidebar,
 * no hero, no provider-health / usage / backend-version display of
 * any kind. The command line is an accelerator, not the only path:
 * the home MintForm and the visible links work without learning
 * the grammar.
 *
 * Grammar (Bloomberg-style): MINT FUNCTION <GO> — e.g.
 * `<mint> LIQ <GO>`. A bare mint starts that investigation; a
 * function typed without a mint runs against the open investigation.
 * Unknown input shows a plain-language hint, never a raw error.
 * `/` focuses the bar from anywhere (desktop).
 *
 * The interactive bar reads the URL (`usePathname`), so it lives
 * behind a Suspense boundary — otherwise the investigation route
 * cannot prerender. The fallback is the same bar, inert.
 */

const FN_ANCHOR: Record<string, string> = {
  DES: "des",
  MKT: "mkt",
  POOL: "pools",
  LIQ: "liq",
  EVID: "evid",
  ASK: "ask",
};

const FN_LABEL: Record<string, string> = {
  DES: "identity",
  MKT: "market",
  POOL: "pools",
  LIQ: "liquidity",
  EVID: "evidence",
  ASK: "assistant",
};

const FN_CODES = Object.keys(FN_ANCHOR);
const START_FAILED =
  "That investigation couldn't be started. Check the mint address and try again; if it keeps failing, try again in a moment.";

type CommandAction =
  | { kind: "hint"; message: string }
  | { kind: "start"; mint: string; anchor?: string }
  | { kind: "anchor"; anchor: string }
  | { kind: "route"; href: string };

function hint(message: string): CommandAction {
  return { kind: "hint", message };
}

function parseCommand(raw: string, investigationId: string | null): CommandAction {
  const tokens = raw.trim().split(/\s+/).filter(Boolean);
  // A typed <GO> is forgiven — the key is the button.
  const last = tokens[tokens.length - 1]?.toUpperCase();
  if (last === "GO" || last === "<GO>") tokens.pop();
  if (tokens.length === 0) {
    return hint(
      "Paste a Solana mint address to start. Add a section code — DES, MKT, POOL, LIQ, EVID or ASK — to jump straight to it.",
    );
  }
  if (tokens.length > 2) {
    return hint(
      "Type a mint, optionally followed by one section code — for example, <mint> LIQ.",
    );
  }

  const [first, second] = tokens;
  const firstUpper = first.toUpperCase();
  const mint = firstUpper === "JOB" ? DEMO_MINT : first;
  const isMint = firstUpper === "JOB" || validateMint(mint) === null;

  if (!second) {
    if (firstUpper === "MON") return { kind: "route", href: "/#recent" };
    if (firstUpper === "HIST") return { kind: "route", href: "/history" };
    if (firstUpper === "HELP") return { kind: "route", href: "/#about" };
    if (FN_ANCHOR[firstUpper]) {
      if (!investigationId) {
        return hint(
          `${firstUpper} needs an investigation open. Paste a mint first — or type JOB for the demo token.`,
        );
      }
      return { kind: "anchor", anchor: FN_ANCHOR[firstUpper] };
    }
    if (isMint) return { kind: "start", mint };
    // validateMint's messages are already plain language.
    return hint(validateMint(mint) ?? "That doesn't look like a Solana mint address.");
  }

  // Two tokens: mint + function.
  if (!isMint) {
    return hint(
      "The first word should be a mint address — a 32–44 character base58 address. Type HELP for the guide.",
    );
  }
  const secondUpper = second.toUpperCase();
  if (secondUpper === "MON" || secondUpper === "HIST" || secondUpper === "HELP") {
    return hint(
      "MON, HIST and HELP are navigation commands. Type a mint with DES, MKT, POOL, LIQ, EVID or ASK to open a section.",
    );
  }
  if (!FN_ANCHOR[secondUpper]) {
    return hint(
      "I know DES, MKT, POOL, LIQ, EVID and ASK. Try <mint> LIQ, for example.",
    );
  }
  return { kind: "start", mint, anchor: FN_ANCHOR[secondUpper] };
}

function investigationIdFromPath(pathname: string | null): string | null {
  if (!pathname) return null;
  const match = pathname.match(/^\/investigations\/([^/]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

/** Inert bar shown while the interactive bar streams in. Same
 *  heights, so nothing shifts when it swaps. */
function CommandBarFallback() {
  return (
    <div className="mx-auto flex w-full max-w-[1180px] items-center gap-2 px-3 py-2 sm:px-5">
      <span className="shrink-0 font-mono text-sm font-bold tracking-wide text-accent">
        TAILPROOF&gt;
      </span>
      <span className="h-11 min-w-0 flex-1 border border-line-strong bg-surface" aria-hidden />
      <span className="h-11 shrink-0 bg-accent px-4 font-mono text-xs font-bold tracking-[0.08em] text-accent-ink inline-flex items-center" aria-hidden>
        &lt;GO&gt;
      </span>
    </div>
  );
}

function CommandBar() {
  const router = useRouter();
  const pathname = usePathname();
  const inputRef = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState("");
  const [hintText, setHintText] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [now, setNow] = useState<Date | null>(null);
  const [hash, setHash] = useState("");

  const investigationId = investigationIdFromPath(pathname);

  // Time-only clock, WAT (terminal.html §3.1 — clock carries time
  // only; no status dot, no health). Client-only to avoid a
  // hydration mismatch; mono tabular figures keep the width stable.
  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const t = setInterval(tick, 30_000);
    return () => clearInterval(t);
  }, []);

  // Track the URL hash so the active function code wears amber.
  useEffect(() => {
    const sync = () => setHash(window.location.hash);
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);

  // "/" focuses the command bar from anywhere (desktop).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (
        t &&
        (t.tagName === "INPUT" ||
          t.tagName === "TEXTAREA" ||
          t.tagName === "SELECT" ||
          t.isContentEditable)
      ) {
        return;
      }
      e.preventDefault();
      inputRef.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Navigating to a new page resets the command bar: the typed value
  // and hint belong to the page they were typed on — a Recent-row
  // navigation used to leave the previous mint and hint behind.
  // This is the documented "adjust state during render" pattern for
  // resetting state when a value changes (not an effect: calling
  // setState synchronously in an effect is a cascading render).
  // Hash-only jumps (section links) do not change the pathname, so
  // the bar keeps its state there; the "/" focus shortcut, the
  // grammar, and hint behaviour on the page itself are untouched.
  // The start is reset too: a successful start navigates away while
  // `starting` is still true, which would otherwise leave the bar
  // disabled on the new page.
  const [prevPathname, setPrevPathname] = useState(pathname);
  if (prevPathname !== pathname) {
    setPrevPathname(pathname);
    setValue("");
    setHintText(null);
    setStarting(false);
  }

  const wat = now
    ? new Intl.DateTimeFormat("en-GB", {
        timeZone: "Africa/Lagos",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).format(now)
    : null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (starting) return;
    const action = parseCommand(value, investigationId);
    if (action.kind === "hint") {
      setHintText(action.message);
      return;
    }
    if (action.kind === "route") {
      setHintText(null);
      router.push(action.href);
      return;
    }
    if (action.kind === "anchor") {
      setHintText(null);
      router.push(`${pathname}#${action.anchor}`);
      return;
    }
    // start
    setHintText(null);
    setStarting(true);
    try {
      const { investigation_id } = await startInvestigation(action.mint);
      router.push(
        `/investigations/${investigation_id}${action.anchor ? `#${action.anchor}` : ""}`,
      );
    } catch (err) {
      // A 503's backend detail is itself the plain-language outage
      // message (see lib/api.ts); anything else keeps the fixed hint.
      setHintText(
        isStoreUnavailableError(err) ? err.message : START_FAILED,
      );
      setStarting(false);
    }
  }

  return (
    <>
      <div className="mx-auto flex w-full max-w-[1180px] items-center gap-2 px-3 py-2 sm:px-5">
        <Link
          href="/"
          className="shrink-0 font-mono text-sm font-bold tracking-wide text-accent"
          aria-label="Tailproof — home"
        >
          TAILPROOF&gt;
        </Link>
        <form
          onSubmit={submit}
          className="flex min-w-0 flex-1 items-center gap-2"
          role="search"
          aria-label="Command line"
        >
          <input
            ref={inputRef}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="Mint address, or JOB"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            inputMode="text"
            disabled={starting}
            aria-label="Command line — mint and function"
            aria-describedby={hintText ? "cmd-hint" : undefined}
            className="h-11 min-w-0 flex-1 border border-line-strong bg-surface px-3 font-mono text-sm text-fg caret-accent placeholder:text-fg-faint focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={starting}
            className="h-11 shrink-0 bg-accent px-4 font-mono text-xs font-bold tracking-[0.08em] text-accent-ink shadow-glow-primary touch-manipulation hover:bg-accent-dim active:scale-[0.98] disabled:opacity-50"
          >
            &lt;GO&gt;
          </button>
        </form>
        {investigationId && (
          <span
            className="hidden shrink-0 font-mono text-xs text-fg-faint lg:block"
            title={`Investigation ${investigationId}`}
          >
            INV {investigationId.slice(0, 8)}…{investigationId.slice(-6)}
          </span>
        )}
        {wat && (
          <span className="hidden shrink-0 font-mono text-xs text-fg-faint md:block">
            WAT {wat}
          </span>
        )}
      </div>

      {/* Function codes — visible links to the section anchors
          (contract: #des #mkt #pools #liq #evid #ask). Typed, not
          menu'd, on mobile — so this row is desktop only. R-04 /
          DEF-768: the row is horizontally scrollable (scrollbar
          hidden) so a wide nav can never clip a link at the viewport
          edge, and the descriptive labels hide below lg so the full
          code row fits at 768px. */}
      <nav
        className="mx-auto hidden w-full max-w-[1180px] items-center gap-1 overflow-x-auto border-t border-line px-3 py-1.5 font-mono text-xs [scrollbar-width:none] sm:px-5 md:flex [&::-webkit-scrollbar]:hidden"
        aria-label="Functions"
      >
        {FN_CODES.map((code) => {
          const active = hash === `#${FN_ANCHOR[code]}`;
          return (
            <Link
              key={code}
              href={`#${FN_ANCHOR[code]}`}
              aria-current={active ? "true" : undefined}
              className={
                active
                  ? "shrink-0 border-b-2 border-accent px-1.5 py-1 font-bold text-accent"
                  : "shrink-0 border-b-2 border-transparent px-1.5 py-1 text-fg-muted hover:text-fg"
              }
            >
              {code}
              <span className="ml-1.5 hidden font-normal normal-case text-fg-faint lg:inline">
                {FN_LABEL[code]}
              </span>
            </Link>
          );
        })}
        <span className="px-1 text-fg-dim" aria-hidden>
          ·
        </span>
        <Link
          href="/#recent"
          className="shrink-0 border-b-2 border-transparent px-1.5 py-1 text-fg-muted hover:text-fg"
        >
          MON
          <span className="ml-1.5 hidden font-normal normal-case text-fg-faint lg:inline">
            recent
          </span>
        </Link>
        {/* History link (WS3: the AppNav History-link idea, carried
            into the terminal's own nav — no sidebar, D-33). Wears
            amber on /history like an active function code. */}
        <Link
          href="/history"
          aria-current={pathname === "/history" ? "page" : undefined}
          className={
            pathname === "/history"
              ? "shrink-0 border-b-2 border-accent px-1.5 py-1 font-bold text-accent"
              : "shrink-0 border-b-2 border-transparent px-1.5 py-1 text-fg-muted hover:text-fg"
          }
        >
          HIST
          <span className="ml-1.5 hidden font-normal normal-case text-fg-faint lg:inline">
            history
          </span>
        </Link>
        <Link
          href="/#about"
          className="shrink-0 border-b-2 border-transparent px-1.5 py-1 text-fg-muted hover:text-fg"
        >
          HELP
          <span className="ml-1.5 hidden font-normal normal-case text-fg-faint lg:inline">
            guide
          </span>
        </Link>
        <span className="ml-auto hidden shrink-0 text-fg-dim lg:block">
          / focuses the command line
        </span>
      </nav>

      {hintText && (
        <p
          id="cmd-hint"
          role="status"
          className="border-t border-line bg-surface px-3 py-1.5 font-mono text-xs leading-relaxed text-fg-muted sm:px-5"
        >
          <span className="text-accent" aria-hidden>
            ›{" "}
          </span>
          {hintText}
        </p>
      )}
    </>
  );
}

/** Quiet footer status line. No health, usage, or version.
 *  R-08: investigation pages carry their own status bar (ENGINE /
 *  DURATION / INV) — the global footer would stack a second footer
 *  ~40px below it, so it is hidden on /investigations/*. This reads
 *  the pathname, so it renders behind a Suspense boundary (the
 *  fallback shows the footer; it swaps out after hydration on
 *  investigation pages). */
function ShellFooter() {
  const pathname = usePathname();
  if (pathname?.startsWith("/investigations/")) return null;
  return (
    <footer className="border-t border-line bg-surface-2">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap gap-x-4 gap-y-1 px-4 py-2 font-mono text-label text-fg-faint sm:px-5">
        <span>TAILPROOF</span>
        <span>Evidence-led Solana token intelligence</span>
        <span className="ml-auto">No numeric score · No safety claim</span>
      </div>
    </footer>
  );
}

function ShellFooterFallback() {
  return (
    <footer className="border-t border-line bg-surface-2">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap gap-x-4 gap-y-1 px-4 py-2 font-mono text-label text-fg-faint sm:px-5">
        <span>TAILPROOF</span>
        <span>Evidence-led Solana token intelligence</span>
        <span className="ml-auto">No numeric score · No safety claim</span>
      </div>
    </footer>
  );
}

/** Mobile bottom nav — top-level navigation only. The
 *  investigation-page phone switcher (Report / Pools / Ask) belongs
 *  to workstream C, not this nav. R-07: the active item wears amber
 *  + aria-current. Reads pathname + hash, so it renders behind a
 *  Suspense boundary like the footer.
 *
 *  360px fix (handover known defect): the four links are flex-1,
 *  and a flex item's min-width:auto floor is its mono label's
 *  min-content width — on a narrow viewport (or a wider fallback
 *  mono, or scaled text) the row's floor exceeded the viewport and
 *  the nav painted past 360px. Links now carry min-w-0 so the row
 *  can never exceed the nav box, the nav clips any bleed at its own
 *  edges (overflow-hidden), and labels shrink slightly below 400px
 *  so "INVESTIGATE" keeps margin inside its share. */
function MobileNav() {
  const pathname = usePathname();
  const [hash, setHash] = useState("");
  useEffect(() => {
    const sync = () => setHash(window.location.hash);
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const mobileActive =
    pathname === "/"
      ? hash === "#recent"
        ? "Recent"
        : hash === "#about"
          ? "About"
          : "Investigate"
      : pathname === "/history"
        ? "History"
        : null;
  return (
    <nav
      className="fixed inset-x-0 bottom-0 z-40 flex w-full items-stretch justify-around overflow-hidden border-t border-line bg-surface-2 pb-[env(safe-area-inset-bottom)] md:hidden"
      aria-label="Primary mobile"
    >
      {[
        { href: "/", label: "Investigate" },
        { href: "/#recent", label: "Recent" },
        { href: "/history", label: "History" },
        { href: "/#about", label: "About" },
      ].map(({ href, label }) => {
        const active = mobileActive === label;
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={
              active
                ? "flex min-h-14 min-w-0 flex-1 items-center justify-center border-t-2 border-accent font-mono text-xs uppercase tracking-[0.08em] text-accent max-[400px]:text-[11px] max-[400px]:tracking-[0.02em]"
                : "flex min-h-14 min-w-0 flex-1 items-center justify-center border-t-2 border-transparent font-mono text-xs uppercase tracking-[0.08em] text-fg-muted hover:text-fg max-[400px]:text-[11px] max-[400px]:tracking-[0.02em]"
            }
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

function MobileNavFallback() {
  return (
    <nav
      className="fixed inset-x-0 bottom-0 z-40 flex w-full items-stretch justify-around overflow-hidden border-t border-line bg-surface-2 pb-[env(safe-area-inset-bottom)] md:hidden"
      aria-label="Primary mobile"
    >
      {[
        { href: "/", label: "Investigate" },
        { href: "/#recent", label: "Recent" },
        { href: "/history", label: "History" },
        { href: "/#about", label: "About" },
      ].map(({ href, label }) => (
        <Link
          key={href}
          href={href}
          className="flex min-h-14 min-w-0 flex-1 items-center justify-center border-t-2 border-transparent font-mono text-xs uppercase tracking-[0.08em] text-fg-muted hover:text-fg max-[400px]:text-[11px] max-[400px]:tracking-[0.02em]"
        >
          {label}
        </Link>
      ))}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-ink text-fg">
      {/* Command bar — persistent, top, every screen. */}
      <header className="sticky top-0 z-40 border-b border-line-strong bg-surface-2">
        <Suspense fallback={<CommandBarFallback />}>
          <CommandBar />
        </Suspense>
      </header>

      {/* Content — full width up to the terminal's 1180px measure. */}
      <main className="mx-auto w-full max-w-[1180px] flex-1 px-4 pb-28 pt-5 sm:px-5 lg:pb-16 lg:pt-6">
        {children}
      </main>

      <Suspense fallback={<ShellFooterFallback />}>
        <ShellFooter />
      </Suspense>

      <Suspense fallback={<MobileNavFallback />}>
        <MobileNav />
      </Suspense>
    </div>
  );
}
