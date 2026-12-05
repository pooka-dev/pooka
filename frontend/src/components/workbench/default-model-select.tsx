"use client";

import { useDefaultModel } from "@/domain/runtime/use-default-model";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Notice, fieldClass, hintClass, selectClass, type RuntimeInfo } from "./shared";

const AUTO = "";

/**
 * The model a chat runner starts new chats with. Without a choice the runner's newest model runs
 * (the newest release for an API key, the CLI's recommended model for a CLI).
 */
export function DefaultModelSelect({ runtime }: { runtime: RuntimeInfo }) {
  const ui = useWorkspaceText();
  const choose = useDefaultModel(runtime.id);
  const models = runtime.models ?? [];
  if (!runtime.available || !models.length) return null;
  const saved = runtime.saved_model ?? null;
  const missing = saved !== null && !models.some((item) => item.id === saved);
  const value = choose.isPending ? choose.variables ?? AUTO : missing ? AUTO : saved ?? AUTO;
  const automatic = saved === null || missing ? models.find((item) => item.id === runtime.model) : undefined;
  const name = (label: string) => label.replace(/\s*\(recommended\)$/i, "");
  return (
    <div className="space-y-1">
      <label className={fieldClass}>{ui("기본 모델")}
        <select
          className={selectClass}
          value={value}
          disabled={choose.isPending}
          onChange={(event) => choose.mutate(event.target.value || null)}
        >
          <option value={AUTO}>
            {automatic ? ui("자동 · {0}", [name(automatic.label)]) : ui("자동 (최신 모델)")}
          </option>
          {models.map((item) => (
            <option key={item.id} value={item.id}>{name(item.label)}</option>
          ))}
        </select>
      </label>
      {missing && (
        <p className={hintClass}>
          {ui("고른 기본 모델 {0}을(를) 이 실행기에서 찾을 수 없어 자동으로 고른 모델을 씁니다.", [saved])}
        </p>
      )}
      <Notice error={choose.error} />
    </div>
  );
}
