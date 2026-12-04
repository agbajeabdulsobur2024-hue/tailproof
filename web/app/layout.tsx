import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { AppShell } from "@/components/AppShell";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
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
 * matches the obsidian ground (#080B10) in both schemes — this app
 * is dark-only. Zoom is never disabled; 16px inputs (globals.css)
 * are what stops the iOS input zoom.
 */
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
  themeColor: "#080b10",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
