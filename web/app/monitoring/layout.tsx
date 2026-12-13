import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tailproof — Watching",
  description: "Write a plain-words watch rule, confirm the strict preview, and Tailproof checks on its own. Sign-in to create a rule; recorded specimen needs no account.",
  alternates: { canonical: "/monitoring" },
  openGraph: {
    title: "Tailproof — Watching",
    description: "Write a plain-words watch rule, confirm the strict preview, and Tailproof checks on its own. Sign-in to create a rule; recorded specimen needs no account.",
    url: "/monitoring",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Watching",
    description: "Write a plain-words watch rule, confirm the strict preview, and Tailproof checks on its own. Sign-in to create a rule; recorded specimen needs no account.",
    images: ["/icon.svg"],
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
