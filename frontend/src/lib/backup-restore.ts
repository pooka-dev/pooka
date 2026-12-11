import type { WorkspaceFileEntry } from "@/api/workspaces";

const BACKUP_STAMP = /(?:-before-restore)?-\d{8}-\d{6}(?:-\d+)?(?=\.[^.]+$|$)/;

/**
 * Workspace-relative path a backup restores to: the recorded original location, or for older
 * backups without one, `files/` plus the name without its timestamp.
 */
export function backupRestoreTarget(backup: Pick<WorkspaceFileEntry, "name" | "original">): string {
  return backup.original || `files/${backup.name.replace(BACKUP_STAMP, "")}`;
}
