import { SettingsView } from "@/components/SettingsView";

/**
 * Settings (spec §3.1): access, monitoring & notifications,
 * connected interfaces, data controls. Everything on the page is
 * real and states plainly what does not exist yet — no account, no
 * backend preferences store, public API/MCP disabled by default.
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
