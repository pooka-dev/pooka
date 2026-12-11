"use client";

import { useEffect, useState } from "react";
import { Code2, Wrench } from "lucide-react";
import { Button } from "@/components/ui/button";
import { artifactErrorText, buildHtmlArtifactDocument, prepareReactArtifact } from "@/lib/artifact-runtime";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { ArtifactFrame } from "./artifact-frame";

type Prepared = { document: string; error: null } | { document: null; error: string | null };

interface ScriptArtifactViewProps {
  kind: "html" | "react";
  source: string;
  title: string;
  /** Read-only permission cannot ask the runner to change the artifact. */
  canFix: boolean;
  onFix: (reason: string) => void;
  onViewSource: () => void;
  className?: string;
}

/** An HTML or React artifact: prepared outside the frame, then run isolated (P04). */
export function ScriptArtifactView({
  kind,
  source,
  title,
  canFix,
  onFix,
  onViewSource,
  className,
}: ScriptArtifactViewProps) {
  const ui = useWorkspaceText();
  const [prepared, setPrepared] = useState<Prepared>(() =>
    kind === "html" ? { document: buildHtmlArtifactDocument(source), error: null } : { document: null, error: null },
  );

  useEffect(() => {
    if (kind === "html") {
      setPrepared({ document: buildHtmlArtifactDocument(source), error: null });
      return;
    }
    let live = true;
    setPrepared({ document: null, error: null });
    void prepareReactArtifact(source).then((result) => {
      if (!live) return;
      if (result.ok) return setPrepared({ document: result.document, error: null });
      const detail = artifactErrorText(result.detail);
      const message =
        result.reason === "unsupported"
          ? ui("지원하지 않는 라이브러리: {0}", [detail])
          : result.reason === "default-export"
            ? ui("결과물에 기본으로 내보낸 컴포넌트가 하나 있어야 합니다")
            : result.reason === "runtime"
              ? ui("결과물 실행 도구를 불러오지 못했습니다")
              : ui("결과물 실행 중 오류: {0}", [detail]);
      setPrepared({ document: null, error: message });
    });
    return () => {
      live = false;
    };
  }, [kind, source, ui]);

  const actions = (reason: string) => (
    <span className="flex items-center gap-1">
      <Button
        type="button"
        size="compact"
        variant="outline"
        disabled={!canFix}
        title={canFix ? undefined : ui("읽기만 권한에서는 바꿀 수 없습니다")}
        onClick={() => onFix(reason)}
      >
        <Wrench aria-hidden="true" className="size-3" />
        {ui("고쳐 달라고 쓰기")}
      </Button>
      <Button type="button" size="compact" variant="ghost" onClick={onViewSource}>
        <Code2 aria-hidden="true" className="size-3" />
        {ui("원문 보기")}
      </Button>
      {!canFix && <span className="text-muted-foreground">{ui("읽기만 권한에서는 바꿀 수 없습니다")}</span>}
    </span>
  );

  if (prepared.error) {
    return (
      <div role="alert" className="text-meta flex min-h-72 flex-col items-start gap-2 rounded-md border p-4">
        <span className="break-words">{prepared.error}</span>
        {actions(prepared.error)}
      </div>
    );
  }
  return <ArtifactFrame document={prepared.document} title={title} className={className} errorActions={actions} />;
}
