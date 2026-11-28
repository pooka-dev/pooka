"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import {
  Notice,
  fieldClass,
  hintClass,
  sectionClass,
  selectClass,
  useWorkbenchData,
} from "./shared";

interface LocalModel {
  base_url: string;
  model: string;
}
interface Probe {
  base_url: string;
  models: string[];
}

export function LocalModelPanel({ refreshDoctor }: { refreshDoctor: () => Promise<unknown> }) {
  const ui = useWorkspaceText();
  const id = useId();
  const current = useWorkbenchData<LocalModel>("runtime/local-model");
  const [endpoint, setEndpoint] = useState<string | null>(null);
  const [model, setModel] = useState("");
  const url = endpoint ?? current.data?.base_url ?? "";
  const probe = useMutation({
    mutationFn: (base_url: string) =>
      apiClient.post<Probe>("/workbench/runtime/local-model/probe", { base_url }),
    onSuccess: ({ models }) => {
      const prior = current.data?.model;
      setModel(prior && models.includes(prior) ? prior : "");
    },
    retry: false,
  });
  const save = useMutation({
    mutationFn: (config: LocalModel) =>
      apiClient.put<LocalModel>("/workbench/runtime/local-model", config),
    onSuccess: async () => {
      await Promise.all([current.refetch(), refreshDoctor()]);
      setEndpoint(null);
      probe.reset();
    },
    retry: false,
  });
  const busy = probe.isPending || save.isPending;
  return (
    <section className={sectionClass}>
      <h3 className="text-heading font-semibold">{ui("로컬 추론 모델")}</h3>
      {current.data?.model && (
        <p className={hintClass}>{ui("현재 설정 ·")} {current.data.model} ({current.data.base_url})
        </p>
      )}
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.reset();
          probe.mutate(url.trim());
        }}
      >
        <label className={fieldClass} htmlFor={id}>{ui("로컬 서버 주소")}
          <Input
            id={id}
            type="url"
            required
            placeholder="http://127.0.0.1:11434/v1"
            value={url}
            disabled={busy}
            onChange={(e) => {
              setEndpoint(e.target.value);
              probe.reset();
              save.reset();
              setModel("");
            }}
          />
        </label>
        <Button size="sm" variant="outline" type="submit" disabled={busy || !url.trim()}>
          {probe.isPending ? ui("조회 중…") : ui("설치된 모델 조회")}
        </Button>
      </form>
      {probe.data &&
        (probe.data.models.length ? (
          <div className="space-y-2">
            <label className={fieldClass}>{ui("문서 작업에 사용할 모델")}
              <select
                className={selectClass}
                value={model}
                disabled={busy}
                onChange={(e) => setModel(e.target.value)}
              >
                <option value="">{ui("모델 선택")}</option>
                {probe.data.models.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <Button
              size="sm"
              disabled={busy || !model}
              onClick={() => save.mutate({ base_url: probe.data.base_url, model })}
            >{ui("로컬 모델 저장")}
            </Button>
          </div>
        ) : (
          <p role="status" className={hintClass}>{ui("이 서버에서 조회된 모델이 없습니다.")}
          </p>
        ))}
      {save.isSuccess && (
        <p role="status" className={hintClass}>{ui("로컬 모델을 저장했습니다.")}
        </p>
      )}
      <Notice error={current.error ?? probe.error ?? save.error} />
    </section>
  );
}
