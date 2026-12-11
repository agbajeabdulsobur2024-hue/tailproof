import { TaskListView } from "@/components/TaskListView";
import { AudienceLead } from "@/components/AudienceMode";

/**
 * Agent tasks (spec §3.1 Investigations / §3.2 parts 2 and 9): the
 * durable WS1/WS2/WS6 task surface. The list calls the real task
 * API; when the deployment's public surface is disabled or this
 * browser holds no key, it renders the honest gated state instead
 * of data — never a failure, never fake data.
 */
export default function TasksPage() {
  return (
    <div className="space-y-6">
      <section aria-label="Agent tasks">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Agent tasks
        </h1>
        <AudienceLead surface="tasks" className="mt-4 max-w-2xl" headingClassName="sr-only" />
      </section>
      <TaskListView />
    </div>
  );
}
