import { Suspense } from "react";
import { TaskDetailView } from "@/components/TaskDetailView";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * One agent task: progress, result, evidence and action history
 * (spec §3.2 parts 2 and 9). The id is a route param; the view
 * fetches the task and its progress/result/evidence from the real
 * task API.
 *
 * The `params` promise is awaited inside a Suspense-wrapped inner
 * component (the investigation route's pattern): runtime data stays
 * behind the boundary instead of blocking prerendering.
 */
async function TaskDetailRouteInner({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <TaskDetailView key={id} taskId={id} />;
}

export default function TaskDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <Suspense
      fallback={
        <div className="space-y-3" aria-label="Loading task">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-12 w-full" />
        </div>
      }
    >
      <TaskDetailRouteInner params={params} />
    </Suspense>
  );
}
