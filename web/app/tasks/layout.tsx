import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tailproof — Agent tasks",
  description: "Tailproof investigation tasks, their evidence and their conclusions.",
  alternates: { canonical: "/tasks" },
  openGraph: {
    title: "Tailproof — Agent tasks",
    description: "Tailproof investigation tasks, their evidence and their conclusions.",
    url: "/tasks",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Agent tasks",
    description: "Tailproof investigation tasks, their evidence and their conclusions.",
    images: ["/icon.svg"],
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
