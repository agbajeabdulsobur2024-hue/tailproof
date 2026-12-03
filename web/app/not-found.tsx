import Link from "next/link";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="space-y-4 py-10">
      <h1 className="text-2xl font-semibold tracking-tight">Page not found</h1>
      <p className="text-sm leading-relaxed text-fg-muted">
        That page doesn&apos;t exist. If you followed an investigation
        link, the investigation may have been lost when the backend
        restarted.
      </p>
      <Button asChild>
        <Link href="/">Investigate a token</Link>
      </Button>
    </div>
  );
}
