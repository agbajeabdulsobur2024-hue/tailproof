import type { Metadata, Viewport } from "next";
import { Plus_Jakarta_Sans, Geist_Mono } from "next/font/google";
import "./globals.css";
import { AppShell } from "@/components/AppShell";

// Plus Jakarta Sans for prose/headings (weights 400–900 per the
// design docs; the family tops out at 800, so 800 is the heaviest
// weight loaded — headings use 700/800). Geist Mono stays for ALL
// data (mints, pool addresses, figures, timestamps, classification
// tags), loaded from next/font/google — the real Geist Mono source,
// not a system stack. Geist Mono is loaded with explicit weights
// 400–700 (typography audit, 6 Dec 2026): mono figures and tags
// use font-semibold/font-bold at call sites, and without the
// weights the browser would synthesize the bold instead of using
// the font's true semibold/bold cuts.
// Plus Jakarta Sans has no optical-size axis, so there is no opsz
// tuning to apply — hierarchy comes from weight + size + leading
// (globals.css type scale), as Apple §15 directs.
const jakartaSans = Plus_Jakarta_Sans({
  variable: "--font-jakarta-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700", "800"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
});

export const metadata: Metadata = {
  title: "Tailproof — Solana token intelligence",
  description:
    "Evidence-backed Solana token investigations: identity, pools, market activity, liquidity, and on-chain evidence — with the sources shown, not just the conclusions.",
  // Share-link previews (Phase E share-link feature): a shared
  // investigation URL renders this card. Per-investigation titles
  // are set by generateMetadata on the investigation route; this
  // is the fallback for the home page and any unresolvable id.
  openGraph: {
    title: "Tailproof — Solana token intelligence",
    description:
      "Evidence-backed Solana token investigations: identity, pools, market activity, liquidity, and on-chain evidence — with the sources shown, not just the conclusions.",
    type: "website",
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Solana token intelligence",
    description:
      "Evidence-backed Solana token investigations: identity, pools, market activity, liquidity, and on-chain evidence — with the sources shown, not just the conclusions.",
  },
};

/**
 * Mobile-native viewport (mobile-native skill): edge-to-edge under
 * the notch, keyboard resizes content on Android, theme-color
 * matches the white page ground (#ffffff) — this app is light-only
 * (founder direction, 6 Dec 2026). Zoom is never disabled; 16px
 * inputs (globals.css) are what stops the iOS input zoom.
 */
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
  themeColor: "#ffffff",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      className={`${jakartaSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
