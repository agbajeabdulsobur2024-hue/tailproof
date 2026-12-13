import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tailproof — Evidence search",
  description: "Search stored evidence files behind Tailproof investigations and verify their fingerprints.",
  alternates: { canonical: "/evidence" },
  openGraph: {
    title: "Tailproof — Evidence search",
    description: "Search stored evidence files behind Tailproof investigations and verify their fingerprints.",
    url: "/evidence",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Evidence search",
    description: "Search stored evidence files behind Tailproof investigations and verify their fingerprints.",
    images: ["/icon.svg"],
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
