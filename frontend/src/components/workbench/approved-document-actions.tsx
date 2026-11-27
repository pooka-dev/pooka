"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Notice, roomPath, type DocumentRun } from "./shared";

type SaveResult = { cancelled: true } | { cancelled: false; path: string; cleanupWarning?: boolean } | { error: string };
type SaveDocument = (room: string, run: string, filename: string) => Promise<SaveResult>;

export function ApprovedDocumentActions({
  room,
  version,
}: {
  room: string;
  version: Pick<DocumentRun, "id" | "workbook_filename">;
}) {
  const ui = useWorkspaceText();
  const [nativeSave, setNativeSave] = useState<SaveDocument | null>();
  useEffect(() => {
    const bridge = (
      window as Window & { agentKitDesktop?: { saveApprovedDocument?: SaveDocument } }
    ).agentKitDesktop;
    if (typeof bridge?.saveApprovedDocument === "function")
      setNativeSave(() => bridge.saveApprovedDocument);
    else setNativeSave(null);
  }, []);
  const save = useMutation({
    mutationFn: async () => {
      if (!nativeSave) return;
      const result = await nativeSave(room, version.id, version.workbook_filename);
      if ("error" in result) throw new Error(result.error);
      return result.cancelled ? undefined : result;
    },
  });
  const url =
    "/api/workbench/" +
    roomPath(room) +
    "/documents/runs/" +
    encodeURIComponent(version.id) +
    "/approved-file";
  return (
    <div className="space-y-2">
      {nativeSave !== null ? (
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={!nativeSave || save.isPending}
          onClick={() => save.mutate()}
        >{ui("사본 저장")}
        </Button>
      ) : (
        <Button asChild size="sm" variant="outline">
          <a href={url} download>{ui("사본 저장")}
          </a>
        </Button>
      )}
      <Notice error={save.error} />
      {save.data && (
        <p className="text-meta wrap-anywhere" role="status">{ui("저장 위치 ·")} {save.data.path}
          {save.data.cleanupWarning && (" " + ui("· 임시 파일을 정리하지 못했습니다.") + "")}
        </p>
      )}
    </div>
  );
}
