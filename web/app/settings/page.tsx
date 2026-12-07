import { SettingsView } from "@/components/SettingsView";

/**
 * Settings (spec §3.1): access, monitoring & notifications,
 * connected interfaces, data controls. Everything on the page is
 * real and states plainly what does not exist yet — no backend
 * preferences store. Sign-in (Auth0) is deployed; signed-out use
 * stays anonymous. The public API is disabled by default and
 * enabled on this deployment; MCP is not exposed.
 */
export default function SettingsPage() {
  return (
    <div className="space-y-6">
      <section aria-label="Settings">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Settings
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-fg-muted">
          Access, notifications, connected interfaces, and the data
          this browser holds.
        </p>
      </section>
      <SettingsView />
    </div>
  );
}
