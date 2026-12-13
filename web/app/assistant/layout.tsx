import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tailproof — Ask Tailproof",
  description: "Ask about a checked Solana token in plain words. Answers cite stored evidence and name blind spots.",
  alternates: { canonical: "/assistant" },
  openGraph: {
    title: "Tailproof — Ask Tailproof",
    description: "Ask about a checked Solana token in plain words. Answers cite stored evidence and name blind spots.",
    url: "/assistant",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Ask Tailproof",
    description: "Ask about a checked Solana token in plain words. Answers cite stored evidence and name blind spots.",
    images: ["/icon.svg"],
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
