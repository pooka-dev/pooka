"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronRight,
  Ellipsis,
  FolderOpen,
  Plus,
  RefreshCw,
  Shield,
  Trash2,
  Upload,
  Wrench,
} from "lucide-react";
import {
  addSingleBox,
  configureExtensionSecrets,
  deleteExtension,
  enableAllDiscovered,
  enableDiscoveredExtension,
  fetchExtensionsCatalog,
  importPluginFolder,
  previewSingleBox,
  probeExtension,
  reloginExtension,
  toggleExtension,
  trustExtension,
  uploadPluginArchive,
  type DiscoveryEnableResult,
  type ExtensionItem,
  type ExtensionsCatalog,
  type PluginImportSummary,
  type SingleBoxPreview,
} from "@/api/extensions-catalog";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { DiscoveryResultLine, discoveryResultText } from "@/components/workbench/discovery-result-line";
import { PERMISSION_LEVELS } from "@/components/workbench/permission-chip";
import { Notice, WorkbenchStatus, hintClass, sectionClass, selectClass } from "@/components/workbench/shared";
import { useUpdateExtensionSettings } from "@/domain/runtime/use-extension-settings";
import type { PermissionLevel } from "@/lib/cli-chat-preferences";
import { chooseDesktopFolder, hasDesktopFolderBridge } from "@/lib/desktop-folders";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { toast } from "sonner";
import { useAuthStore } from "@/stores";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { CollapsibleText } from "./collapsible-text";

const STATUS_BADGE: Record<string, { label: string; tone: "neutral" | "success" | "warning" | "danger" }> = {
  available: { label: "사용 가능", tone: "neutral" },
  linked: { label: "연결됨", tone: "success" },
  trusted: { label: "신뢰함", tone: "success" },
  login_needed: { label: "로그인 필요", tone: "warning" },
  config_needed: { label: "설정 필요", tone: "warning" },
  missing: { label: "찾을 수 없음", tone: "danger" },
  offline: { label: "연결 끊김", tone: "danger" },
};

const KIND_LABEL: Record<string, string> = {
  skill: "Skill",
  connector: "Connector",
  plugin: "플러그인",
};

const FAILURE_LABEL: Record<string, string> = {
  folder_missing: "폴더 없음",
  unreadable: "폴더를 읽을 수 없음",
  import_failed: "가져오지 못함",
};

const listClass = "grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2";
const wrapClass = "min-w-0 break-words [overflow-wrap:anywhere]";

function placeholderItem(fields: Pick<ExtensionItem, "slug" | "kind" | "name"> & Partial<ExtensionItem>): ExtensionItem {
  return {
    description: "",
    source: "manual",
    enabled: true,
    status: "available",
    toggle_readonly: false,
    can_delete: true,
    trusted: false,
    env_keys: [],
    tool_names: [],
    children: [],
    ...fields,
  };
}

function withEnabled(catalog: ExtensionsCatalog, items: ExtensionItem[]): ExtensionsCatalog {
  const known = new Set([...catalog.enabled, ...catalog.disabled].map((item) => item.slug));
  const added = items.filter((item) => !known.has(item.slug));
  const slugs = new Set(items.map((item) => item.slug));
  return {
    ...catalog,
    discovered: catalog.discovered.filter((item) => !slugs.has(item.slug)),
    enabled: [...added, ...catalog.enabled],
  };
}

type PluginPreviewSource =
  | { kind: "file"; file: File; summary: PluginImportSummary }
  | { kind: "folder"; folderPath: string; summary: PluginImportSummary };

export function ExtensionsSettings() {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const openSettings = useSettingsViewStore((state) => state.open);
  const queryClient = useQueryClient();
  const [boxText, setBoxText] = useState("");
  const [preview, setPreview] = useState<{ text: string; result: SingleBoxPreview } | null>(null);
  const [pluginPreview, setPluginPreview] = useState<PluginPreviewSource | null>(null);
  const [dragging, setDragging] = useState(false);
  const [boxError, setBoxError] = useState<string | null>(null);
  const [addNotice, setAddNotice] = useState<string | null>(null);
  const [expandedPlugins, setExpandedPlugins] = useState<Record<string, boolean>>({});
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const [confirmLevel5, setConfirmLevel5] = useState(false);
  const [confirmDeleteItem, setConfirmDeleteItem] = useState<ExtensionItem | null>(null);
  const [deleteReturnFocusEl, setDeleteReturnFocusEl] = useState<HTMLElement | null>(null);
  const [configTarget, setConfigTarget] = useState<{ slug: string; name: string; envKeys: string[] } | null>(null);
  const [configValues, setConfigValues] = useState<Record<string, string>>({});
  const [enableResult, setEnableResult] = useState<{ added: number; failed: number } | null>(null);
  const [committing, setCommitting] = useState(false);
  const dropSectionRef = useRef<HTMLElement>(null);
  const boxRef = useRef<HTMLTextAreaElement>(null);
  const previewActionRef = useRef<HTMLButtonElement>(null);
  const inspectSeq = useRef(0);
  const committingRef = useRef(false);
  const boxTextRef = useRef(boxText);
  boxTextRef.current = boxText;
  const discoveredHeadingRef = useRef<HTMLHeadingElement>(null);

  const catalogQuery = useQuery({
    queryKey: ["workbench", userId, "extensions"],
    queryFn: ({ signal }) => fetchExtensionsCatalog(signal),
    staleTime: 5_000,
    retry: false,
  });

  const catalogKey = ["workbench", userId, "extensions"] as const;
  /** The catalog request also checks runners and can be slow, so changes show in the cache first. */
  const patchCatalog = (change: (catalog: ExtensionsCatalog) => ExtensionsCatalog) =>
    queryClient.setQueryData<ExtensionsCatalog>(catalogKey, (prev) => (prev ? change(prev) : prev));
  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: catalogKey }),
      queryClient.invalidateQueries({ queryKey: ["workbench", userId, "runtime/skills"] }),
      queryClient.invalidateQueries({ queryKey: ["workbench", userId, "runtime/extension-settings"] }),
    ]);
  const invalidate = () => {
    void refresh();
  };

  const applyEnableResult = (res: DiscoveryEnableResult) => {
    const addedSet = new Set(res.items ?? []);
    const failureMap = new Map(
      (res.failures ?? []).map((failure) => [failure.slug, failure.reason]),
    );
    patchCatalog((catalog) => {
      const moved = catalog.discovered
        .filter((item) => addedSet.has(item.slug))
        .map((item) => ({ ...item, enabled: true, source: "discovered" }));
      const next = withEnabled(catalog, moved);
      return {
        ...next,
        discovered: next.discovered.map((item) => {
          const reason = failureMap.get(item.slug);
          if (!reason) return item;
          const typedReason =
            reason === "folder_missing" || reason === "unreadable" || reason === "import_failed"
              ? reason
              : "import_failed";
          return { ...item, failure_reason: typedReason };
        }),
      };
    });
    setEnableResult((res.failed ?? 0) > 0 ? { added: res.added, failed: res.failed ?? 0 } : null);
    void refresh();
  };

  const updateSettings = useUpdateExtensionSettings();
  const enableError = (err: unknown) =>
    toast.error(err instanceof Error ? ui(err.message) : ui("가져오지 못함"));
  const enableAllMut = useMutation({
    mutationFn: enableAllDiscovered,
    onError: enableError,
    onSuccess: (res) => applyEnableResult(res),
  });
  const enableOneMut = useMutation({
    mutationFn: (slug: string) => enableDiscoveredExtension(slug),
    onError: enableError,
    onSuccess: (res) => applyEnableResult(res),
  });
  const toggleMut = useMutation({
    mutationFn: ({ slug, enabled }: { slug: string; enabled: boolean }) => toggleExtension(slug, enabled),
    onSuccess: (_res, { slug, enabled }) => {
      patchCatalog((catalog) => {
        const all = [...catalog.enabled, ...catalog.disabled];
        const moved = all.find((item) => item.slug === slug);
        if (!moved) return catalog;
        const rest = (list: ExtensionItem[]) => list.filter((item) => item.slug !== slug);
        return enabled
          ? { ...catalog, enabled: [{ ...moved, enabled }, ...rest(catalog.enabled)], disabled: rest(catalog.disabled) }
          : { ...catalog, enabled: rest(catalog.enabled), disabled: [{ ...moved, enabled }, ...rest(catalog.disabled)] };
      });
      void refresh();
    },
  });
  const trustMut = useMutation({
    mutationFn: ({ slug, trusted }: { slug: string; trusted: boolean }) => trustExtension(slug, trusted),
    onSuccess: invalidate,
  });
  const probeMut = useMutation({
    mutationFn: (slug: string) => probeExtension(slug),
    onSuccess: invalidate,
  });
  const reloginMut = useMutation({
    mutationFn: (slug: string) => reloginExtension(slug),
    onSuccess: invalidate,
  });
  const deleteMut = useMutation({
    mutationFn: (slug: string) => deleteExtension(slug),
    onSuccess: (_res, slug) => {
      setConfirmDeleteItem(null);
      const rest = (list: ExtensionItem[]) => list.filter((item) => item.slug !== slug);
      patchCatalog((catalog) => ({ ...catalog, enabled: rest(catalog.enabled), disabled: rest(catalog.disabled) }));
      void refresh();
    },
  });
  const configMut = useMutation({
    mutationFn: ({ slug, values }: { slug: string; values: Record<string, string> }) =>
      configureExtensionSecrets(slug, values),
    onSuccess: () => {
      setConfigTarget(null);
      setConfigValues({});
      invalidate();
    },
  });

  async function handleInspectText() {
    const checked = boxText;
    if (!checked.trim()) return;
    const seq = ++inspectSeq.current;
    setBoxError(null);
    setAddNotice(null);
    setPluginPreview(null);
    try {
      const result = await previewSingleBox(checked);
      if (seq !== inspectSeq.current) return;
      setPreview({ text: checked, result });
    } catch (err) {
      if (seq !== inspectSeq.current) return;
      setPreview(null);
      setBoxError(
        err instanceof Error
          ? err.message
          : ui("연결 정보를 확인하지 못했습니다. 주소나 네트워크를 확인하고 다시 시도하세요."),
      );
    }
  }

  function closePreview() {
    inspectSeq.current += 1;
    setPreview(null);
    setPluginPreview(null);
    boxRef.current?.focus();
  }

  function beginCommit() {
    if (committingRef.current) return false;
    committingRef.current = true;
    setCommitting(true);
    setBoxError(null);
    return true;
  }

  function endCommit() {
    committingRef.current = false;
    setCommitting(false);
  }

  async function handleCommitText() {
    const shown = preview;
    if (!shown || !beginCommit()) return;
    try {
      const res = await addSingleBox(shown.text);
      if (boxTextRef.current === shown.text) setBoxText("");
      setPreview(null);
      if (res.skipped > 0) {
        setAddNotice(ui("{0}개 추가 · {1}개는 이미 있음", [res.added, res.skipped]));
      }
      const added = new Set(res.items);
      patchCatalog((catalog) =>
        withEnabled(
          catalog,
          [...shown.result.connectors, ...shown.result.skills]
            .filter((candidate) => added.has(candidate.slug))
            .map((candidate) =>
              placeholderItem({
                slug: candidate.slug,
                kind: candidate.kind,
                name: candidate.name,
                transport: candidate.transport,
                remote_host: candidate.remote_host,
                env_keys: candidate.env_keys,
                tool_names: candidate.tools,
              }),
            ),
        ),
      );
      boxRef.current?.focus();
      await refresh();
    } catch (err) {
      setBoxError(err instanceof Error ? err.message : ui("이미 등록된 확장입니다."));
    } finally {
      endCommit();
    }
  }

  async function handleDropFile(file: File) {
    const seq = ++inspectSeq.current;
    setBoxError(null);
    setPreview(null);
    setPluginPreview(null);
    try {
      const summary = await uploadPluginArchive(file, false);
      if (seq !== inspectSeq.current) return;
      setPluginPreview({ kind: "file", file, summary });
    } catch (err) {
      if (seq !== inspectSeq.current) return;
      setBoxError(
        err instanceof Error ? err.message : ui("가져올 수 있는 스킬이나 연결이 없습니다."),
      );
    }
  }

  async function handlePickPluginFolder() {
    const seq = ++inspectSeq.current;
    setBoxError(null);
    setPreview(null);
    setPluginPreview(null);
    let chosen: string | null = null;
    if (hasDesktopFolderBridge()) {
      chosen = await chooseDesktopFolder();
    } else if (typeof window !== "undefined") {
      chosen = window.prompt(ui("플러그인 폴더 선택"))?.trim() || null;
    }
    if (!chosen || seq !== inspectSeq.current) return;
    try {
      const summary = await importPluginFolder(chosen, false);
      if (seq !== inspectSeq.current) return;
      setPluginPreview({ kind: "folder", folderPath: chosen, summary });
    } catch (err) {
      if (seq !== inspectSeq.current) return;
      setBoxError(
        err instanceof Error ? err.message : ui("가져올 수 있는 스킬이나 연결이 없습니다."),
      );
    }
  }

  async function handleCommitPlugin() {
    if (!pluginPreview || !beginCommit()) return;
    try {
      const committed =
        pluginPreview.kind === "file"
          ? await uploadPluginArchive(pluginPreview.file, true)
          : await importPluginFolder(pluginPreview.folderPath, true);
      const summary = committed?.slug ? committed : pluginPreview.summary;
      setPluginPreview(null);
      const soloSkill =
        summary.format === "standalone_skill" &&
        summary.skills.length === 1 &&
        summary.connectors.length === 0
          ? summary.skills[0]
          : undefined;
      patchCatalog((catalog) =>
        withEnabled(catalog, [
          soloSkill
            ? placeholderItem({
                slug: soloSkill.slug,
                kind: "skill",
                name: soloSkill.name,
                description: soloSkill.description ?? summary.description,
                source: "imported",
              })
            : placeholderItem({
                slug: summary.slug,
                kind: "plugin",
                name: summary.name,
                description: summary.description,
                source: "imported",
                children: [
                  ...summary.skills.map((skill) => ({
                    slug: skill.slug,
                    kind: "skill",
                    name: skill.name,
                    description: skill.description ?? "",
                    enabled: true,
                    status: "available",
                    trusted: false,
                    env_keys: [],
                    tool_names: [],
                  })),
                  ...summary.connectors.map((connector) => ({
                    slug: connector.slug,
                    kind: "connector",
                    name: connector.name,
                    description: "",
                    enabled: true,
                    status: "available",
                    trusted: false,
                    transport: connector.transport,
                    remote_host: connector.remote_host,
                    env_keys: connector.env_keys,
                    tool_names: [],
                  })),
                ],
              }),
        ]),
      );
      boxRef.current?.focus();
      await refresh();
    } catch (err) {
      setBoxError(err instanceof Error ? err.message : ui("이미 등록된 확장입니다."));
    } finally {
      endCommit();
    }
  }

  const dropHandlerRef = useRef(handleDropFile);
  dropHandlerRef.current = handleDropFile;

  // Bind drag/drop via DOM ref to avoid jsx-a11y/no-noninteractive-element-interactions on <section>.
  useEffect(() => {
    const el = dropSectionRef.current;
    if (!el) return;
    const onDragOver = (e: globalThis.DragEvent) => {
      e.preventDefault();
      setDragging(true);
    };
    const onDragLeave = () => setDragging(false);
    const onDrop = (e: globalThis.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      const file = e.dataTransfer?.files?.[0];
      if (file) void dropHandlerRef.current(file);
    };
    el.addEventListener("dragover", onDragOver);
    el.addEventListener("dragleave", onDragLeave);
    el.addEventListener("drop", onDrop);
    return () => {
      el.removeEventListener("dragover", onDragOver);
      el.removeEventListener("dragleave", onDragLeave);
      el.removeEventListener("drop", onDrop);
    };
  }, []);

  const previewOpen = Boolean(preview || pluginPreview);
  useEffect(() => {
    if (previewOpen) previewActionRef.current?.focus();
  }, [previewOpen]);

  const catalog = catalogQuery.data;
  const defaultLevel = catalog?.default_permission_level ?? 3;
  const enableableCount = catalog?.discovered.filter((item) => !item.failure_reason).length ?? 0;
  const hasDiscovered = (catalog?.discovered.length ?? 0) > 0;

  useEffect(() => {
    if (!hasDiscovered || useSettingsViewStore.getState().focusTarget !== "discovered") return;
    useSettingsViewStore.getState().takeFocusTarget();
    discoveredHeadingRef.current?.scrollIntoView?.({ block: "start" });
    discoveredHeadingRef.current?.focus({ preventScroll: true });
  }, [hasDiscovered]);

  function renderExtensionRow(item: ExtensionItem, inDiscovered: boolean) {
    const badge = STATUS_BADGE[item.status] ?? STATUS_BADGE.available!;
    const expanded = Boolean(expandedPlugins[item.slug]);
    const toolsShown = Boolean(expandedTools[item.slug]);
    const hasChildren = item.kind === "plugin" && item.children.length > 0;
    const isRemote = item.kind === "connector" && item.transport === "http";

    return (
      <li
        key={item.slug}
        className="border-workspace-divider grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2 rounded-md border p-3"
      >
        <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
          <div className="flex min-w-0 flex-1 basis-56 items-start gap-2">
            {hasChildren && (
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-expanded={expanded}
                aria-label={ui("구성 요소 보기")}
                onClick={() =>
                  setExpandedPlugins((prev) => ({ ...prev, [item.slug]: !prev[item.slug] }))
                }
              >
                {expanded ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
              </Button>
            )}
            <div className="min-w-0 flex-1">
              <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                <span className={`text-body font-medium ${wrapClass}`}>{item.name}</span>
                <WorkbenchStatus tone="neutral">
                  {ui(KIND_LABEL[item.kind] ?? item.kind)}
                </WorkbenchStatus>
                {item.source === "bundled" && (
                  <WorkbenchStatus tone="neutral">{ui("동봉")}</WorkbenchStatus>
                )}
                <WorkbenchStatus tone={badge.tone}>{ui(badge.label)}</WorkbenchStatus>
              </div>
              {item.description && (
                <CollapsibleText text={item.description} className={`${hintClass} mt-0.5`} />
              )}
              {item.failure_reason && (
                <p className="text-meta text-status-warning mt-0.5">
                  {ui(FAILURE_LABEL[item.failure_reason] ?? FAILURE_LABEL.import_failed!)}
                </p>
              )}
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-1.5">
            {inDiscovered ? (
              <Button
                type="button"
                size="compact"
                variant="outline"
                disabled={enableOneMut.isPending}
                onClick={() => enableOneMut.mutate(item.slug)}
              >
                {ui("연동")}
              </Button>
            ) : (
              <>
                <Button
                  type="button"
                  size="compact"
                  variant={item.enabled ? "outline" : "default"}
                  disabled={item.toggle_readonly || toggleMut.isPending}
                  onClick={() => toggleMut.mutate({ slug: item.slug, enabled: !item.enabled })}
                >
                  {item.enabled ? ui("연동 해제") : ui("연동")}
                </Button>
                <DropdownMenu modal={false}>
                  <DropdownMenuTrigger asChild>
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={ui("{0} 메뉴", [item.name])}
                      onClick={(e) => {
                        setDeleteReturnFocusEl(e.currentTarget);
                      }}
                    >
                      <Ellipsis aria-hidden="true" className="size-4" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    {hasChildren && (
                      <DropdownMenuItem
                        onSelect={() =>
                          setExpandedPlugins((prev) => ({ ...prev, [item.slug]: !prev[item.slug] }))
                        }
                      >
                        {ui("구성 요소 보기")}
                      </DropdownMenuItem>
                    )}
                    {item.kind === "connector" && (
                      <DropdownMenuItem
                        onSelect={() =>
                          trustMut.mutate({ slug: item.slug, trusted: !item.trusted })
                        }
                      >
                        <Shield aria-hidden="true" className="size-4" />
                        {item.trusted ? ui("신뢰 해제") : ui("신뢰 표시")}
                      </DropdownMenuItem>
                    )}
                    {item.kind === "connector" && item.source !== "bundled" && (
                      <DropdownMenuItem
                        onSelect={() =>
                          setExpandedTools((prev) => ({ ...prev, [item.slug]: !prev[item.slug] }))
                        }
                      >
                        <Wrench aria-hidden="true" className="size-4" />
                        {ui("도구 목록 보기")}
                      </DropdownMenuItem>
                    )}
                    {item.kind === "connector" && item.source !== "bundled" && (
                      <DropdownMenuItem onSelect={() => probeMut.mutate(item.slug)}>
                        <RefreshCw aria-hidden="true" className="size-4" />
                        {ui("다시 시도")}
                      </DropdownMenuItem>
                    )}
                    {isRemote && (
                      <DropdownMenuItem onSelect={() => reloginMut.mutate(item.slug)}>
                        {ui("다시 로그인")}
                      </DropdownMenuItem>
                    )}
                    {item.kind === "connector" && item.env_keys.length > 0 && (
                      <DropdownMenuItem
                        onSelect={() => {
                          setConfigTarget({
                            slug: item.slug,
                            name: item.name,
                            envKeys: item.env_keys,
                          });
                          setConfigValues({});
                        }}
                      >
                        {ui("키 설정")}
                      </DropdownMenuItem>
                    )}
                    {item.can_delete && (
                      <DropdownMenuItem
                        className="text-status-danger"
                        onSelect={() => setConfirmDeleteItem(item)}
                      >
                        <Trash2 aria-hidden="true" className="size-4" />
                        {ui("삭제")}
                      </DropdownMenuItem>
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              </>
            )}
          </div>
        </div>

        {toolsShown && item.kind === "connector" && (
          <div className={`border-workspace-divider bg-muted/30 text-meta rounded-md border px-2.5 py-2 ${wrapClass}`}>
            {item.tool_names.length > 0 ? (
              <p>
                {ui("할 수 있는 일")}: {item.tool_names.join(", ")}
              </p>
            ) : (
              <p className="text-muted-foreground">{ui("확인된 도구가 아직 없습니다.")}</p>
            )}
          </div>
        )}

        {hasChildren && expanded && (
          <ul className="border-workspace-divider ml-6 grid min-w-0 grid-cols-[minmax(0,1fr)] gap-1.5 border-l pl-3">
            {item.children.map((ch) => {
              const chBadge = STATUS_BADGE[ch.status] ?? STATUS_BADGE.available!;
              return (
                <li
                  key={ch.slug}
                  className="text-meta flex min-w-0 flex-wrap items-start justify-between gap-2 py-1"
                >
                  <div className="min-w-0 flex-1 basis-48">
                    <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                      <span className={`font-medium ${wrapClass}`}>{ch.name}</span>
                      <WorkbenchStatus tone="neutral">
                        {ui(KIND_LABEL[ch.kind] ?? ch.kind)}
                      </WorkbenchStatus>
                      <WorkbenchStatus tone={chBadge.tone}>{ui(chBadge.label)}</WorkbenchStatus>
                    </div>
                    {ch.description && (
                      <CollapsibleText text={ch.description} className={`${hintClass} mt-0.5`} />
                    )}
                  </div>
                  {ch.kind === "connector" && (
                    <div className="flex flex-wrap items-center gap-1">
                      <Button
                        type="button"
                        size="compact"
                        variant="ghost"
                        onClick={() => trustMut.mutate({ slug: ch.slug, trusted: !ch.trusted })}
                      >
                        {ch.trusted ? ui("신뢰 해제") : ui("신뢰 표시")}
                      </Button>
                      <Button
                        type="button"
                        size="compact"
                        variant="ghost"
                        onClick={() =>
                          setExpandedTools((prev) => ({ ...prev, [ch.slug]: !prev[ch.slug] }))
                        }
                      >
                        {ui("도구 목록 보기")}
                      </Button>
                      <Button
                        type="button"
                        size="compact"
                        variant="ghost"
                        onClick={() => probeMut.mutate(ch.slug)}
                      >
                        {ui("다시 시도")}
                      </Button>
                      {ch.transport === "http" && (
                        <Button
                          type="button"
                          size="compact"
                          variant="ghost"
                          onClick={() => reloginMut.mutate(ch.slug)}
                        >
                          {ui("다시 로그인")}
                        </Button>
                      )}
                      {ch.env_keys.length > 0 && (
                        <Button
                          type="button"
                          size="compact"
                          variant="ghost"
                          onClick={() => {
                            setConfigTarget({
                              slug: ch.slug,
                              name: ch.name,
                              envKeys: ch.env_keys,
                            });
                            setConfigValues({});
                          }}
                        >
                          {ui("키 설정")}
                        </Button>
                      )}
                    </div>
                  )}
                  {expandedTools[ch.slug] && ch.kind === "connector" && (
                    <div className={`border-workspace-divider bg-muted/30 text-meta w-full rounded-md border px-2 py-1 ${wrapClass}`}>
                      {ch.tool_names.length > 0 ? (
                        <p>
                          {ui("할 수 있는 일")}: {ch.tool_names.join(", ")}
                        </p>
                      ) : (
                        <p className="text-muted-foreground">{ui("확인된 도구가 아직 없습니다.")}</p>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </li>
    );
  }

  const deleteSkillsCount = confirmDeleteItem?.children.filter((c) => c.kind === "skill").length ?? 0;
  const deleteConnsCount = confirmDeleteItem?.children.filter((c) => c.kind === "connector").length ?? 0;

  return (
    <div className="space-y-4">
      <p className={hintClass}>
        {ui(
          "스킬과 연결을 연동하면 모든 실행기에서 씁니다. 연결이 기기 밖으로 보내는 호출은 권한에 따라 허용을 묻습니다.",
        )}
      </p>

      <p role="status" className="sr-only">
        {enableResult ? discoveryResultText(ui, enableResult.added, enableResult.failed) : ""}
      </p>
      {enableResult && (
        <DiscoveryResultLine
          added={enableResult.added}
          failed={enableResult.failed}
          focusDetails
          onDetails={() => {
            setEnableResult(null);
            discoveredHeadingRef.current?.scrollIntoView?.({ block: "start" });
            discoveredHeadingRef.current?.focus({ preventScroll: true });
          }}
          onClose={() => setEnableResult(null)}
        />
      )}

      {/* Default permission level */}
      <section className={sectionClass} aria-label={ui("권한 기본값")}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-body font-semibold">{ui("권한 기본값")}</h3>
            <p className={hintClass}>
              {ui("새 대화는 이 수준으로 시작합니다. 실제 값을 보내는 호출은 어느 수준에서도 묻습니다.")}
            </p>
          </div>
          <select
            aria-label={ui("권한 기본값")}
            className={`${selectClass} w-auto`}
            value={defaultLevel}
            disabled={updateSettings.isPending}
            onChange={(e) => {
              const next = Number(e.target.value) as PermissionLevel;
              if (next === 5) {
                setConfirmLevel5(true);
                return;
              }
              updateSettings.mutate(
                { default_permission_level: next },
                { onSuccess: invalidate },
              );
            }}
          >
            {PERMISSION_LEVELS.map((lv) => (
              <option key={lv.level} value={lv.level}>
                {lv.level}. {ui(lv.name)}
              </option>
            ))}
          </select>
        </div>
      </section>

      {/* Single-box Add & Plugin Drop (F4, F6) */}
      <section
        ref={dropSectionRef}
        className={`${sectionClass} ${dragging ? "ring-ring ring-2" : ""}`}
        aria-label={ui("추가")}
      >
        <div className="grid gap-2">
          <textarea
            ref={boxRef}
            aria-label={ui("주소, 명령, 설정(JSON·TOML)을 붙여 넣거나 ZIP·폴더를 끌어다 놓으세요")}
            placeholder={ui("주소, 명령, 설정(JSON·TOML)을 붙여 넣거나 ZIP·폴더를 끌어다 놓으세요")}
            rows={2}
            value={boxText}
            onChange={(e) => {
              setBoxText(e.target.value);
              inspectSeq.current += 1;
              setPreview(null);
              setPluginPreview(null);
              setBoxError(null);
            }}
            className="border-input bg-card text-body w-full resize-y rounded-md border px-3 py-2"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-3">
              <label className="text-meta text-muted-foreground hover:text-foreground inline-flex cursor-pointer items-center gap-1.5">
                <Upload aria-hidden="true" className="size-3.5" />
                <span>ZIP · .mcpb · .dxt</span>
                <input
                  type="file"
                  accept=".zip,.mcpb,.dxt"
                  className="sr-only"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.currentTarget.value = "";
                    if (file) void handleDropFile(file);
                  }}
                />
              </label>
              <Button
                type="button"
                size="compact"
                variant="ghost"
                onClick={() => void handlePickPluginFolder()}
              >
                <FolderOpen aria-hidden="true" className="size-3.5" />
                {ui("플러그인 폴더 선택")}
              </Button>
            </div>
            {!preview && !pluginPreview && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!boxText.trim()}
                onClick={() => void handleInspectText()}
              >
                <Plus aria-hidden="true" className="size-4" />
                {ui("Check")}
              </Button>
            )}
          </div>
        </div>

        {dragging && (
          <p className="text-meta text-primary font-medium">{ui("놓으면 내용을 확인합니다")}</p>
        )}

        {boxError && (
          <p role="alert" className="text-meta text-status-danger">
            {ui(boxError)}
          </p>
        )}
        {addNotice && (
          <p role="status" className="text-meta text-status-success">
            {addNotice}
          </p>
        )}

        {preview && (
          <div className="border-workspace-divider bg-muted/40 grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2 rounded-md border p-3">
            {preview.result.connectors.map((c) => (
              <div key={c.slug} className={`grid gap-0.5 text-meta ${wrapClass}`}>
                <p className="text-body font-medium">
                  {c.name} · {c.transport === "http" ? ui("원격 연결") : ui("기기 안 연결")}
                </p>
                <p className="text-muted-foreground">
                  {ui("보내는 곳")}:{" "}
                  {c.remote_host ?? ui("알 수 없음 · 호출마다 확인")}
                </p>
                {c.description && <CollapsibleText text={c.description} className={hintClass} />}
                {c.command_preview && (
                  <p className="text-meta font-mono break-all">{c.command_preview}</p>
                )}
                {c.env_keys.length > 0 && (
                  <p className="text-status-warning">
                    {ui("필요한 키")}: {c.env_keys.join(", ")}
                  </p>
                )}
                {c.auth_state === "login_needed" && (
                  <p className="text-status-warning">
                    {ui("로그인 필요 · 로그인 후 도구 목록 확인")}
                  </p>
                )}
                {c.tools.length > 0 && (
                  <p>
                    {ui("할 수 있는 일")}: {c.tools.slice(0, 5).join(", ")}
                    {c.tools.length > 5 ? ` ${ui("외 {0}개", [c.tools.length - 5])}` : ""}
                  </p>
                )}
              </div>
            ))}
            {preview.result.skills.map((s) => (
              <div key={s.slug} className="min-w-0">
                <p className={`text-body font-medium ${wrapClass}`}>
                  {ui("Skill")}: {s.name}
                </p>
                {s.description && <CollapsibleText text={s.description} className={hintClass} />}
              </div>
            ))}
            <div className="flex items-center gap-2 pt-1">
              <Button
                ref={previewActionRef}
                type="button"
                size="sm"
                disabled={committing}
                onClick={() => void handleCommitText()}
              >
                {preview.result.connectors.some((c) => c.auth_state === "login_needed")
                  ? ui("로그인하고 추가")
                  : ui("추가")}
              </Button>
              <Button type="button" size="sm" variant="ghost" disabled={committing} onClick={closePreview}>
                {ui("취소")}
              </Button>
            </div>
          </div>
        )}

        {pluginPreview && (
          <div className="border-workspace-divider bg-muted/40 grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2 rounded-md border p-3">
            <p className={`text-body font-medium ${wrapClass}`}>
              {pluginPreview.summary.name} · {ui("Skill")} {pluginPreview.summary.skills.length} ·{" "}
              {ui("Connector")} {pluginPreview.summary.connectors.length}
            </p>
            {pluginPreview.summary.description && (
              <CollapsibleText text={pluginPreview.summary.description} className={hintClass} />
            )}
            {pluginPreview.summary.skills.length + pluginPreview.summary.connectors.length > 0 && (
              <ul className={`text-meta grid gap-0.5 ${wrapClass}`}>
                {pluginPreview.summary.skills.map((skill) => (
                  <li key={`s:${skill.slug}`} className="min-w-0">
                    <p>
                      {ui("Skill")}: {skill.name}
                    </p>
                    {skill.description && <CollapsibleText text={skill.description} className={hintClass} />}
                  </li>
                ))}
                {pluginPreview.summary.connectors.map((connector) => (
                  <li key={`c:${connector.slug}`}>
                    {ui("Connector")}: {connector.name}
                  </li>
                ))}
              </ul>
            )}
            {(pluginPreview.summary.skipped_hooks > 0 ||
              pluginPreview.summary.skipped_executables > 0) && (
              <div className="text-meta text-status-warning">
                <p>
                  {ui("가져오지 않는 것")}:{" "}
                  {ui("훅 {0}개, 실행 파일 {1}개", [
                    pluginPreview.summary.skipped_hooks,
                    pluginPreview.summary.skipped_executables,
                  ])}
                </p>
                <p>
                  {ui("POOKA는 플러그인의 스킬과 연결만 씁니다. 훅과 실행 파일은 실행하지 않습니다.")}
                </p>
              </div>
            )}
            <div className="flex items-center gap-2">
              <Button
                ref={previewActionRef}
                type="button"
                size="sm"
                disabled={committing}
                onClick={() => void handleCommitPlugin()}
              >
                {ui("연동")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={committing}
                onClick={closePreview}
              >
                {ui("취소")}
              </Button>
            </div>
          </div>
        )}
      </section>

      {/* Discovered section (hidden when 0) */}
      {(catalog?.discovered.length ?? 0) > 0 && (
        <section className={sectionClass} aria-label={ui("발견됨")}>
          <div className="flex items-center justify-between gap-2">
            <h3 ref={discoveredHeadingRef} tabIndex={-1} className="text-body font-semibold">
              {ui("발견됨")} ({catalog!.discovered.length})
            </h3>
            <Button
              type="button"
              size="sm"
              disabled={enableAllMut.isPending || enableableCount === 0}
              onClick={() => enableAllMut.mutate()}
            >
              {ui("모두 연동")}
            </Button>
          </div>
          <ul className={listClass}>{catalog!.discovered.map((item) => renderExtensionRow(item, true))}</ul>
        </section>
      )}

      {/* Enabled section */}
      <section className={sectionClass} aria-label={ui("연동됨")}>
        <h3 className="text-body font-semibold">
          {ui("연동됨")} ({catalog?.enabled.length ?? 0})
        </h3>
        {catalog && catalog.enabled.length === 0 ? (
          <p className={hintClass}>
            {ui("연동된 확장이 없습니다. 위 입력칸에 추가하거나 발견된 항목을 연동하세요.")}
          </p>
        ) : (
          <ul className={listClass}>{catalog?.enabled.map((item) => renderExtensionRow(item, false))}</ul>
        )}
      </section>

      {/* Disabled section */}
      {(catalog?.disabled.length ?? 0) > 0 && (
        <section className={sectionClass} aria-label={ui("연동 해제")}>
          <h3 className="text-body font-semibold">
            {ui("연동 해제")} ({catalog!.disabled.length})
          </h3>
          <ul className={listClass}>{catalog!.disabled.map((item) => renderExtensionRow(item, false))}</ul>
        </section>
      )}

      {/* Runner support summary */}
      {(catalog?.runners.length ?? 0) > 0 && (
        <section className={sectionClass} aria-label={ui("실행기별 지원")}>
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-body font-semibold">{ui("실행기별 지원")}</h3>
            <Button
              type="button"
              size="compact"
              variant="ghost"
              onClick={(e) => openSettings("runners", e.currentTarget)}
            >
              {ui("실행기 설정")}
            </Button>
          </div>
          <ul className="grid gap-1.5">
            {catalog!.runners.map((r) => (
              <li key={r.id} className="text-meta flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{r.label}</span>
                <span className="text-muted-foreground">
                  {r.status === "all"
                    ? ui("모두 사용")
                    : r.status === "needs_update"
                      ? ui("업데이트 필요 · {0}", [r.version ?? ""])
                      : r.status === "needs_install"
                        ? ui("설치 필요")
                        : r.status === "needs_login"
                          ? ui("로그인 필요")
                          : r.status === "unsupported"
                            ? ui("지원 안 함 · {0}", [r.detail])
                            : ui("미연결")}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Key configuration inline dialog */}
      {configTarget && (
        <ConfirmDialog
          open={true}
          onOpenChange={(open) => {
            if (!open) setConfigTarget(null);
          }}
          title={ui('"{0}" 연결에 필요한 값을 입력해야 합니다', [configTarget.name])}
          description={ui(
            "입력한 값은 이 기기의 키체인에 저장하고, 권한에 따라 요청을 이어갑니다.",
          )}
          cancelLabel={ui("취소")}
          confirmLabel={ui("저장하고 계속")}
          loading={configMut.isPending}
          onConfirm={() =>
            configMut.mutate({ slug: configTarget.slug, values: configValues })
          }
        >
          <div className="grid gap-2">
            {configTarget.envKeys.map((key) => (
              <label key={key} className="grid gap-1 text-meta">
                <span className="font-mono">{key}</span>
                <input
                  type="password"
                  value={configValues[key] ?? ""}
                  onChange={(e) =>
                    setConfigValues((prev) => ({ ...prev, [key]: e.target.value }))
                  }
                  className="border-input bg-card text-body rounded-md border px-2 py-1.5"
                />
              </label>
            ))}
          </div>
        </ConfirmDialog>
      )}

      {/* Level 5 confirm dialog */}
      <ConfirmDialog
        open={confirmLevel5}
        onOpenChange={setConfirmLevel5}
        title={ui("모두 자동으로 바꿀까요?")}
        description={ui(
          "모든 연결이 묻지 않고 호출합니다. 가명은 그대로 보내고, 실제 값을 보내는 호출은 계속 묻습니다.",
        )}
        cancelLabel={ui("취소")}
        confirmLabel={ui("모두 자동")}
        onConfirm={() => {
          setConfirmLevel5(false);
          updateSettings.mutate({ default_permission_level: 5 }, { onSuccess: invalidate });
        }}
      />

      {/* Delete confirm dialog (Cancel first focus + returnFocus + plugin child summary) */}
      <ConfirmDialog
        open={Boolean(confirmDeleteItem)}
        onOpenChange={(open) => {
          if (!open) setConfirmDeleteItem(null);
        }}
        returnFocus={deleteReturnFocusEl}
        title={`${confirmDeleteItem?.name ?? ""} ${ui("삭제")}`}
        description={
          confirmDeleteItem?.kind === "plugin" && confirmDeleteItem.children.length > 0
            ? ui("하위 스킬 {0}개, 연결 {1}개와 복사본·키체인 자격 증명을 함께 삭제합니다.", [
                deleteSkillsCount,
                deleteConnsCount,
              ])
            : ui("복사본과 키체인에 저장한 자격 증명을 함께 삭제합니다.")
        }
        cancelLabel={ui("취소")}
        confirmLabel={ui("삭제")}
        destructive
        loading={deleteMut.isPending}
        onConfirm={() => {
          if (confirmDeleteItem) deleteMut.mutate(confirmDeleteItem.slug);
        }}
      />

      <Notice
        error={
          catalogQuery.error ??
          enableAllMut.error ??
          enableOneMut.error ??
          toggleMut.error ??
          trustMut.error ??
          probeMut.error ??
          reloginMut.error ??
          (probeMut.data && probeMut.data.auth_state !== "ready" && probeMut.data.error
            ? new Error(probeMut.data.error)
            : null) ??
          (reloginMut.data && reloginMut.data.auth_state !== "ready" && reloginMut.data.error
            ? new Error(reloginMut.data.error)
            : null) ??
          deleteMut.error ??
          configMut.error ??
          updateSettings.error
        }
      />
    </div>
  );
}
