import { TaskListView } from "@/components/TaskListView";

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
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-fg-muted">
          Every investigation the agent runs is a durable task — with
          an objective, a state, progress, a result and an action
          history. Open one to see what the agent did, what it found,
          and what is still unknown.
        </p>
      </section>
      <TaskListView />
    </div>
  );
}
