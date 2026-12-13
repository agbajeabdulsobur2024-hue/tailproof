import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tailproof — Sign in",
  description: "Sign in to create plain-words watch rules and receive alerts. Investigations and the recorded specimen need no account.",
  alternates: { canonical: "/signin" },
  openGraph: {
    title: "Tailproof — Sign in",
    description: "Sign in to create plain-words watch rules and receive alerts. Investigations and the recorded specimen need no account.",
    url: "/signin",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Sign in",
    description: "Sign in to create plain-words watch rules and receive alerts. Investigations and the recorded specimen need no account.",
    images: ["/icon.svg"],
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
