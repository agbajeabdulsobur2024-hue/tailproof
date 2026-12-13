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
  metadataBase: new URL(
    "https://accomplished-optimism-production-d09a7522.up.railway.app",
  ),
  title: "Tailproof — Solana token investigation agent",
  description: "Investigates Solana tokens, shows evidence and blind spots, and keeps watching after you leave. No safety score.",
  alternates: { canonical: "/" },
  robots: { index: true, follow: true },
  // Share-link previews (Phase E share-link feature): a shared
  // investigation URL renders this card. Per-investigation titles
  // are set by generateMetadata on the investigation route; this
  // is the fallback for the home page and any unresolvable id.
  openGraph: {
    title: "Tailproof — investigates, then keeps watching",
    description:
      "Evidence and blind spots instead of a safety score. Plain-words watch rules, strict preview, every check logged fired, skipped or gap.",
    type: "website",
    url: "/",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — investigates, then keeps watching",
    description:
      "Evidence and blind spots instead of a safety score. Plain-words watch rules, strict preview, every check logged fired, skipped or gap.",
    images: ["/icon.svg"],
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
