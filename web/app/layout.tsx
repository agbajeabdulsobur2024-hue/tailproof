import type { Metadata } from "next";
import "./globals.css";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "Tailproof — Solana token intelligence",
  description:
    "Evidence-backed Solana token investigations: identity, pools, market activity, liquidity, and on-chain evidence — with the sources shown, not just the conclusions.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
