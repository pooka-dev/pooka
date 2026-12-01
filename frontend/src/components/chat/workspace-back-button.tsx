import { ChevronLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";

export function WorkspaceBackButton({ onBack }: { onBack?: () => void }) {
  const ui = useWorkspaceText();
  const label = ui("뒤로 가기");

  return (
    <Button type="button" size="icon-sm" variant="ghost"
      className="shrink-0 pointer-coarse:size-11" aria-label={label} title={label}
      disabled={!onBack} onClick={onBack}>
      <ChevronLeft aria-hidden="true" />
    </Button>
  );
}
