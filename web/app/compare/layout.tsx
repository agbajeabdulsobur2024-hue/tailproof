import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tailproof — Compare investigations",
  description: "Compare two stored Tailproof investigations side by side, with evidence and blind spots.",
  alternates: { canonical: "/compare" },
  openGraph: {
    title: "Tailproof — Compare investigations",
    description: "Compare two stored Tailproof investigations side by side, with evidence and blind spots.",
    url: "/compare",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Compare investigations",
    description: "Compare two stored Tailproof investigations side by side, with evidence and blind spots.",
    images: ["/icon.svg"],
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
