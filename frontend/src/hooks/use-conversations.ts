"use client";

import { useCallback, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient, ApiError } from "@/lib/api-client";
import { qk } from "@/lib/query-keys";
import { getErrorMessage, setUrlParam } from "@/lib/utils";
import { useConversationStore, useChatStore } from "@/stores";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { useFilePreviewStore } from "@/stores/file-preview-store";
import type { Conversation, ConversationMessage, ConversationListResponse } from "@/types";

interface CreateConversationResponse {
  id: string;
  title?: string;
  created_at: string;
  updated_at: string;
  is_archived: boolean;
  is_demo?: boolean;
}

interface MessagesResponse {
  items: ConversationMessage[];
  total: number;
}

const PAGE_SIZE = 30;
const listPath = "/conversations?include_archived=true&include_workspace_status=true";
let activeMessageRequest: AbortController | null = null;
let pendingMessageOpen: AbortController | null = null;

export function useConversations({ fetchList = true }: { fetchList?: boolean } = {}) {
  const queryClient = useQueryClient();
  const {
    currentConversationId,
    currentMessages,
    isLoading: selectLoading,
    error,
    setCurrentConversationId,
    setCurrentMessages,
    setLoading,
    setError,
  } = useConversationStore();
  const { clearMessages } = useChatStore();
  const hasMoreRef = useRef(true);
  const listKey = qk.conversations.list();
  const { data: list, isLoading: listLoading } = useQuery({
    queryKey: qk.conversations.list(),
    enabled: fetchList,
    refetchInterval: 10_000,
    queryFn: async () => {
      const loaded = queryClient.getQueryData<ConversationListResponse>(listKey)?.items.length ?? 0;
      const response = await apiClient.get<ConversationListResponse>(
        `${listPath}&limit=${Math.min(100, Math.max(PAGE_SIZE, loaded))}`,
      );
      for (let offset = response.items.length; offset < Math.min(loaded, response.total);) {
        const page = await apiClient.get<ConversationListResponse>(`${listPath}&limit=${Math.min(100, loaded - offset)}&skip=${offset}`);
        if (!page.items.length) break;
        response.items.push(...page.items);
        offset += page.items.length;
      }
      hasMoreRef.current = response.items.length < response.total;
      return response;
    },
  });

  const isLoading = listLoading || selectLoading;

  const writeCache = useCallback(
    (updater: (prev: Conversation[]) => Conversation[]) =>
      queryClient.setQueryData<ConversationListResponse>(qk.conversations.list(), (prev) => ({
        total: 0, ...prev, items: updater(prev?.items ?? []),
      })),
    [queryClient],
  );

  const loadMessages = useCallback(
    async (id: string, fromUrl: boolean, recordNavigation = !fromUrl) => {
      // The sidebar and room content use separate hook instances over one room store.
      activeMessageRequest?.abort();
      const controller = new AbortController();
      activeMessageRequest = controller;
      const ownsSelection = () =>
        activeMessageRequest === controller &&
        useConversationStore.getState().currentConversationId === id;

      useConversationStore.setState((state) => ({
        currentConversationId: id,
        navigationVersion: state.navigationVersion + Number(recordNavigation),
        currentMessages: [],
        isLoading: true,
        error: null,
      }));
      clearMessages();
      if (!fromUrl) setUrlParam("id", id);
      try {
        const response = await apiClient.get<MessagesResponse>(`/conversations/${id}/messages`, {
          signal: controller.signal,
        });
        if (ownsSelection()) setCurrentMessages(response.items);
      } catch (err) {
        if (!ownsSelection()) return;
        if (fromUrl) {
          setCurrentConversationId(null);
        } else {
          setError(getErrorMessage(err, "Failed to fetch messages"));
        }
      } finally {
        if (activeMessageRequest === controller) {
          activeMessageRequest = null;
          setLoading(false);
        }
      }
    },
    [clearMessages, setCurrentConversationId, setCurrentMessages, setError, setLoading],
  );

  const fetchConversations = useCallback(async () => {
    const loadingList = queryClient.invalidateQueries({ queryKey: qk.conversations.list() });
    const urlId = new URLSearchParams(window.location.search).get("id");
    if (urlId && useConversationStore.getState().currentConversationId !== urlId) {
      await loadMessages(urlId, true);
    }
    await loadingList;
  }, [loadMessages, queryClient]);

  const selectConversation = useCallback((id: string) => loadMessages(id, false), [loadMessages]);
  const adoptConversation = useCallback((id: string) => loadMessages(id, false, false), [loadMessages]);

  const openConversationAfterLoad = useCallback(async (id: string, stillCurrent?: () => boolean) => {
    const prior = useConversationStore.getState();
    const runVersion = useCliRunGuardStore.getState().runVersion;
    pendingMessageOpen?.abort();
    const controller = new AbortController();
    pendingMessageOpen = controller;
    const canOpen = () => {
      const current = useConversationStore.getState();
      return pendingMessageOpen === controller &&
        current.currentConversationId === prior.currentConversationId &&
        current.navigationVersion === prior.navigationVersion &&
        !useFilePreviewStore.getState().dirty &&
        useCliRunGuardStore.getState().runVersion === runVersion &&
        (stillCurrent?.() ?? true);
    };
    try {
      const response = await apiClient.get<MessagesResponse>(`/conversations/${id}/messages`, {
        signal: controller.signal,
      });
      if (!canOpen()) return "cancelled";
      activeMessageRequest?.abort();
      activeMessageRequest = null;
      clearMessages();
      setUrlParam("id", id);
      useConversationStore.setState((state) => ({
        currentConversationId: id,
        navigationVersion: state.navigationVersion + 1,
        currentMessages: response.items,
        isLoading: false,
        error: null,
      }));
      return "opened";
    } catch (error) {
      if (!canOpen()) return "cancelled";
      return error instanceof ApiError && error.status === 404 ? "missing" : "failed";
    } finally {
      if (pendingMessageOpen === controller) pendingMessageOpen = null;
    }
  }, [clearMessages]);

  const loadingMoreRef = useRef(false);

  const fetchMoreConversations = useCallback(async () => {
    if (!hasMoreRef.current || loadingMoreRef.current) return;
    loadingMoreRef.current = true;
    const current = queryClient.getQueryData<ConversationListResponse>(qk.conversations.list())?.items ?? [];
    try {
      const response = await apiClient.get<ConversationListResponse>(
        `${listPath}&limit=${PAGE_SIZE}&skip=${current.length}`,
      );
      if (response.items.length > 0) {
        writeCache((prev) => {
          const seen = new Set(prev.map((c) => c.id));
          return [...prev, ...response.items.filter((c) => !seen.has(c.id))];
        });
      }
      hasMoreRef.current = current.length + response.items.length < response.total;
    } catch {
    } finally {
      loadingMoreRef.current = false;
    }
  }, [queryClient, writeCache]);

  const createConversation = useCallback(
    async (title?: string): Promise<Conversation | null> => {
      setLoading(true);
      setError(null);
      try {
        const response = await apiClient.post<CreateConversationResponse>("/conversations", {
          title,
        });
        const newConversation: Conversation = {
          id: response.id,
          title: response.title,
          created_at: response.created_at,
          updated_at: response.updated_at,
          is_archived: response.is_archived,
          is_demo: response.is_demo ?? false,
        };
        writeCache((prev) => [newConversation, ...prev]);
        return newConversation;
      } catch (err) {
        const message = getErrorMessage(err, "Failed to create conversation");
        setError(message);
        return null;
      } finally {
        setLoading(false);
      }
    },
    [writeCache, setLoading, setError],
  );

  const archiveConversation = useCallback(
    async (id: string) => {
      try {
        await apiClient.patch(`/conversations/${id}`, { is_archived: true });
        writeCache((prev) => prev.map((c) => (c.id === id ? { ...c, is_archived: true } : c)));
        toast.success("Conversation archived");
      } catch (err) {
        const message = getErrorMessage(err, "Failed to archive conversation");
        setError(message);
        toast.error(message);
      }
    },
    [writeCache, setError],
  );

  const unarchiveConversation = useCallback(
    async (id: string) => {
      try {
        await apiClient.patch(`/conversations/${id}`, { is_archived: false });
        writeCache((prev) => prev.map((c) => (c.id === id ? { ...c, is_archived: false } : c)));
        toast.success("Conversation restored");
      } catch (err) {
        const message = getErrorMessage(err, "Failed to restore conversation");
        setError(message);
        toast.error(message);
      }
    },
    [writeCache, setError],
  );

  const deleteConversation = useCallback(
    async (id: string) => {
      try {
        await apiClient.delete(`/conversations/${id}`);
        writeCache((prev) => prev.filter((c) => c.id !== id));
        if (useConversationStore.getState().currentConversationId === id) {
          setCurrentConversationId(null);
        }
        toast.success("Conversation deleted");
      } catch (err) {
        const message = getErrorMessage(err, "Failed to delete conversation");
        setError(message);
        toast.error(message);
      }
    },
    [writeCache, setCurrentConversationId, setError],
  );

  const renameConversation = useCallback(
    async (id: string, title: string) => {
      try {
        await apiClient.patch(`/conversations/${id}`, { title });
        writeCache((prev) => prev.map((c) => (c.id === id ? { ...c, title } : c)));
        toast.success("Conversation renamed");
      } catch (err) {
        const message = getErrorMessage(err, "Failed to rename conversation");
        setError(message);
        toast.error(message);
      }
    },
    [writeCache, setError],
  );
  const updateActiveKBs = useCallback(
    async (conversationId: string, kbIds: string[]) => {
      writeCache((prev) =>
        prev.map((c) =>
          c.id === conversationId ? { ...c, active_knowledge_base_ids: kbIds } : c,
        ),
      );
      try {
        await apiClient.patch(`/conversations/${conversationId}`, {
          active_knowledge_base_ids: kbIds,
        });
      } catch {
        toast.error("Failed to update knowledge bases");
      }
    },
    [writeCache],
  );

  const startNewChat = useCallback(async () => {
    activeMessageRequest?.abort();
    activeMessageRequest = null;
    setLoading(false);
    // A room with no model messages can still own documents, CLI sessions and schedules.
    clearMessages();
    useConversationStore.setState((state) => ({
      currentConversationId: null,
      currentMessages: [],
      navigationVersion: state.navigationVersion + 1,
    }));
    // Clear the old room URL before the new room ID arrives.
    setUrlParam("id", null);
  }, [clearMessages, setLoading]);

  return {
    conversations: list?.items ?? [],
    attentionCount: list?.attention_count ?? null,
    recentApproved: list?.recent_approved ?? null,
    currentConversationId,
    currentMessages,
    isLoading,
    error,
    fetchConversations,
    fetchMoreConversations,
    hasMore: hasMoreRef.current,
    createConversation,
    selectConversation,
    adoptConversation,
    openConversationAfterLoad,
    archiveConversation,
    unarchiveConversation,
    deleteConversation,
    renameConversation,
    startNewChat,
    updateActiveKBs,
  };
}
