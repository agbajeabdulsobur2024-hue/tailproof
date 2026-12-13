import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tailproof — Settings",
  description: "Beginner or Professional words, sign-in, Telegram linking and watching alerts in the app, and on Telegram if linked.",
  alternates: { canonical: "/settings" },
  openGraph: {
    title: "Tailproof — Settings",
    description: "Beginner or Professional words, sign-in, Telegram linking and watching alerts in the app, and on Telegram if linked.",
    url: "/settings",
    images: [{ url: "/icon.svg", alt: "Tailproof" }],
  },
  twitter: {
    card: "summary",
    title: "Tailproof — Settings",
    description: "Beginner or Professional words, sign-in, Telegram linking and watching alerts in the app, and on Telegram if linked.",
    images: ["/icon.svg"],
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
