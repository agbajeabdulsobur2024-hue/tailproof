import { TaskDetailView } from "@/components/TaskDetailView";

/**
 * One agent task: progress, result, evidence and action history
 * (spec §3.2 parts 2 and 9). The id is a route param; the view
 * fetches the task and its progress/result/evidence from the real
 * task API.
 */
export default async function TaskDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <TaskDetailView taskId={id} />;
}
