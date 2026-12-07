"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import { Notice, disclosureClass, hintClass } from "./shared";

type Result = { title: string; url: string };
type SearchResponse = Result[] | { browser_url: string };

function inspectedLink(url: string) {
  try {
    const parsed = new URL(url);
    if (
      ![
        "https://duckduckgo.com",
        "https://www.duckduckgo.com",
        "https://html.duckduckgo.com",
      ].includes(parsed.origin) ||
      parsed.username ||
      parsed.password
    )
      return undefined;
    return parsed.href;
  } catch {
    return undefined;
  }
}

export function PublicSearch({ path, select }: { path: string; select: (result: Result) => void }) {
  const ui = useWorkspaceText();
  const [query, setQuery] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const action = useMutation({
    mutationFn: ({ text, signal }: { text: string; signal: AbortSignal }) =>
      apiClient.post<SearchResponse>(
        path + "/search",
        { query: text, allow_external: true },
        { signal },
      ),
    retry: false,
    gcTime: 0,
  });
  const data = action.variables?.text === query ? action.data : undefined;
  const results = Array.isArray(data) ? data : [];
  const link = data && !Array.isArray(data) ? inspectedLink(data.browser_url) : undefined;
  return (
    <details className="rounded-card min-w-0 border px-3 py-2">
      <summary className={disclosureClass}>{ui("공개 웹에서 페이지 찾기")}</summary>
      <div className="mt-3 space-y-2">
        <Input
          aria-label={ui("공개 자료 검색어")}
          maxLength={250}
          value={query}
          onChange={(e) => {
            pending.current?.abort();
            action.reset();
            setQuery(e.target.value);
          }}
        />
        <p className={hintClass}>{ui("검색하면 기기에서 개인정보를 검사한 검색어를 DuckDuckGo에 보냅니다.")}
        </p>
        <Button
          type="button"
          size="decision"
          disabled={!query.trim() || action.isPending}
          onClick={() => {
            pending.current?.abort();
            const controller = new AbortController();
            pending.current = controller;
            action.mutate({ text: query, signal: controller.signal });
          }}
        >
          {action.isPending ? ui("검색 중…") : ui("검색어 보내기")}
        </Button>
        <Notice error={action.error} />
        {link && (
          <div className="space-y-1 text-body" role="status">
            <a
              className="text-link underline underline-offset-2"
              href={link}
              target="_blank"
              rel="noreferrer"
            >{ui("브라우저에서 검색 결과 열기")}
            </a>
            <p className={hintClass}>{ui("DuckDuckGo가 브라우저 확인을 요청했습니다. 확인 후 원하는 결과를 열고 주소를 복사해 아래 ‘주소’에 붙여넣으세요.")}
            </p>
          </div>
        )}
        {data && !Array.isArray(data) && !link && (
          <p role="alert" className={hintClass}>{ui("검색 사이트의 확인 주소를 열 수 없습니다.")}
          </p>
        )}
        {Array.isArray(data) && !results.length && (
          <p role="status" className={hintClass}>{ui("검색 결과가 없습니다.")}
          </p>
        )}
        <ul className="space-y-1">
          {results.map((row) => (
            <li key={row.url}>
              <Button
                type="button"
                variant="ghost"
                className="text-link block h-auto max-w-full px-0 text-left underline underline-offset-2"
                onClick={() => select(row)}
              >
                {row.title}
                <span className="text-muted-foreground block text-meta">
                  {new URL(row.url).hostname}
                </span>
              </Button>
            </li>
          ))}
        </ul>
      </div>
    </details>
  );
}
