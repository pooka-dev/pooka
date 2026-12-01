import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FilePseudonymPanel } from "@/components/workbench/file-pseudonym-panel";
import { ImageRedactionPanel } from "@/components/workbench/image-redaction-panel";
import { RunChecklist } from "@/components/workbench/run-checklist";
import { ScheduleDraft } from "@/components/workbench/schedule-proposal";
import { recurrence, room, type PhaseMock } from "./transport";

const linkClass = "text-link underline underline-offset-2";

export function Phase1({ mock }: { mock: PhaseMock }) {
  const [runPath, setRunPath] = useState("");
  const [items, setItems] = useState(mock.readChecklist);
  const [cancelled, setCancelled] = useState(false);
  return (
    <>
      <h1 className="text-heading font-semibold">Phase 1 · 예약과 파일 보호</h1>
      {runPath ? (
        <RunChecklist
          path={runPath}
          items={items}
          refresh={async () => setItems(mock.readChecklist(runPath))}
        />
      ) : cancelled ? (
        <button className={linkClass} onClick={() => setCancelled(false)}>
          예약 다시 작성
        </button>
      ) : (
        <ScheduleDraft
          room={room}
          text="매주 금요일 오후 4시에 이 방에 마감 체크리스트를 올려 줘"
          recurrence={recurrence}
          onDone={() => {
            setItems(mock.readChecklist());
            setRunPath(mock.latestRunPath());
          }}
          onCancel={() => setCancelled(true)}
        />
      )}
      <p>
        <a className={linkClass} href="/samples/notice.txt" download>
          예제 TXT 받기
        </a>
      </p>
      <FilePseudonymPanel resolveRoom={async () => room} />
    </>
  );
}

export function Phase2({ mock }: { mock: PhaseMock }) {
  const [evidence, setEvidence] = useState("");
  return (
    <>
      <h1 className="text-heading font-semibold">Phase 2 · 이미지 근거</h1>
      <p className="flex flex-wrap gap-4">
        <a className={linkClass} href="/samples/notice.png" download>
          예제 PNG 받기
        </a>
        <a className={linkClass} href="/samples/uncertain.png" download>
          판독 보류 PNG 받기
        </a>
      </p>
      <ImageRedactionPanel
        conversationId={room}
        onEvidence={(id, filename) => {
          mock.acceptEvidence(id);
          setEvidence(filename);
        }}
      />
      {evidence && <p role="status">문서 근거로 선택한 파일 · {evidence}</p>}
    </>
  );
}

export function PhaseScreen({ phase, mock }: { phase: 1 | 2; mock: PhaseMock }) {
  const [client] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={client}>
      <main className="mx-auto max-w-2xl space-y-5 px-4 py-6">
        <nav className="flex flex-wrap gap-4" aria-label="페이즈 목업">
          <a href="?phase=1" className={linkClass} aria-current={phase === 1 ? "page" : undefined}>
            Phase 1
          </a>
          <a href="?phase=2" className={linkClass} aria-current={phase === 2 ? "page" : undefined}>
            Phase 2
          </a>
        </nav>
        <p className="text-meta text-muted-foreground">
          합성 파일과 임시 작업방을 사용합니다. 새로 고치면 처음부터 실습할 수 있습니다.
        </p>
        {phase === 1 ? <Phase1 mock={mock} /> : <Phase2 mock={mock} />}
      </main>
    </QueryClientProvider>
  );
}
