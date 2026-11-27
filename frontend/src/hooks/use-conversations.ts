"use client";

import { useCallback, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/api-client";
import { qk } from "@/lib/query-keys";
import { getErrorMessage, setUrlParam } from "@/lib/utils";
import { useConversationStore, useChatStore } from "@/stores";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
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
let activeMessageRequest: AbortController | null = null;

export function useConversations() {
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
  // React Query owns the list: cached across navigations, deduped, no refetch
  // storms (this replaces the old manual fetch + session-singleton guard).
  // Both active and archived are fetched in one call so the sidebar tabs can
  // partition them client-side. Mutations patch the cache directly.
  const { data: conversations = [], isLoading: listLoading } = useQuery({
    queryKey: qk.conversations.list(),
    queryFn: async () => {
      const response = await apiClient.get<ConversationListResponse>(
        `/conversations?limit=${PAGE_SIZE}&include_archived=true`,
      );
      hasMoreRef.current = response.items.length >= PAGE_SIZE;
      return response.items;
    },
  });

  // `isLoading` historically reflected both the list fetch and the
  // select-messages fetch; preserve that union.
  const isLoading = listLoading || selectLoading;

  const writeCache = useCallback(
    (updater: (prev: Conversation[]) => Conversation[]) =>
      queryClient.setQueryData<Conversation[]>(qk.conversations.list(), (prev = []) =>
        updater(prev),
      ),
    [queryClient],
  );

  const loadMessages = useCallback(
    async (id: string, fromUrl: boolean) => {
      // The sidebar and room content use separate hook instances over one room store.
      activeMessageRequest?.abort();
      const controller = new AbortController();
      activeMessageRequest = controller;
      const ownsSelection = () =>
        activeMessageRequest === controller &&
        useConversationStore.getState().currentConversationId === id;

      useConversationStore.setState({
        currentConversationId: id,
        currentMessages: [],
        isLoading: true,
        error: null,
      });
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
    // Refresh the list explicitly, then load a deep-linked room if it still needs loading.
    await queryClient.invalidateQueries({ queryKey: qk.conversations.list() });
    const urlId = new URLSearchParams(window.location.search).get("id");
    if (urlId && useConversationStore.getState().currentConversationId !== urlId) {
      await loadMessages(urlId, true);
    }
  }, [loadMessages, queryClient]);

  const selectConversation = useCallback((id: string) => loadMessages(id, false), [loadMessages]);

  const openConversationAfterLoad = useCallback(async (id: string) => {
    const prior = useConversationStore.getState().currentConversationId;
    const runningAtStart = useCliRunGuardStore.getState().busy;
    activeMessageRequest?.abort();
    const controller = new AbortController();
    activeMessageRequest = controller;
    try {
      const response = await apiClient.get<MessagesResponse>(`/conversations/${id}/messages`, {
        signal: controller.signal,
      });
      if (
        activeMessageRequest !== controller ||
        useConversationStore.getState().currentConversationId !== prior ||
        (!runningAtStart && useCliRunGuardStore.getState().busy)
      ) return false;
      clearMessages();
      setUrlParam("id", id);
      useConversationStore.setState({
        currentConversationId: id,
        currentMessages: response.items,
        isLoading: false,
        error: null,
      });
      return true;
    } catch {
      return false;
    } finally {
      if (activeMessageRequest === controller) {
        activeMessageRequest = null;
        setLoading(false);
      }
    }
  }, [clearMessages, setLoading]);

  const loadingMoreRef = useRef(false);

  const fetchMoreConversations = useCallback(async () => {
    if (!hasMoreRef.current || loadingMoreRef.current) return;
    loadingMoreRef.current = true;
    const current = queryClient.getQueryData<Conversation[]>(qk.conversations.list()) ?? [];
    try {
      const response = await apiClient.get<ConversationListResponse>(
        `/conversations?limit=${PAGE_SIZE}&skip=${current.length}&include_archived=true`,
      );
      if (response.items.length > 0) {
        // Dedupe in case a refetch raced with the append.
        writeCache((prev) => {
          const seen = new Set(prev.map((c) => c.id));
          return [...prev, ...response.items.filter((c) => !seen.has(c.id))];
        });
      }
      hasMoreRef.current = response.items.length >= PAGE_SIZE;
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
        // Mirror the old store behavior: clear the active selection if it was
        // the conversation we just removed.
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
    setCurrentMessages([]);
    setCurrentConversationId(null);
    // Strip the stale ?id= immediately so a refresh mid-flight lands on a
    // fresh /chat instead of the old conversation. The new id will be set
    // by the WS conversation_created event on first message.
    setUrlParam("id", null);
  }, [clearMessages, setCurrentMessages, setCurrentConversationId, setLoading]);

  return {
    conversations,
    currentConversationId,
    currentMessages,
    isLoading,
    error,
    fetchConversations,
    fetchMoreConversations,
    hasMore: hasMoreRef.current,
    createConversation,
    selectConversation,
    openConversationAfterLoad,
    archiveConversation,
    unarchiveConversation,
    deleteConversation,
    renameConversation,
    startNewChat,
    updateActiveKBs,
  };
}
