import type { Metadata, Viewport } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { AppShell } from "@/components/AppShell";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Tailproof — On-Chain Forensic Investigation",
  description: "Verifiable liquidity, volume, and pool coverage telemetry.",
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
      className={`${inter.variable} ${jetbrainsMono.variable}`}
    >
      <body className="min-h-screen bg-ground font-sans text-ink antialiased selection:bg-accent-tint selection:text-accent">
        {/* Beginner/Professional flash guard: stamp the stored
            audience preference on <html> before hydration so a
            Professional reader never flashes the Beginner gist.
            Default (unset) is Beginner; see globals.css. */}
        <script
          dangerouslySetInnerHTML={{
            __html:
              "try{if(localStorage.getItem('tailproof_audience_mode')==='professional')document.documentElement.dataset.audience='professional'}catch(e){}",
          }}
        />
        {/* Reconciliation (spec §4.1 has no shell, the app needs
            one): AppShell provides the footer, TourMount, and
            FeatureWalkthroughProvider around every route. */}
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
