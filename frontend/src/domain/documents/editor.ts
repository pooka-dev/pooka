import { useMutation, useQuery } from "@tanstack/react-query";
import { discardEditor, importWorkspaceWorkbook, readEditor, saveEditor } from "@/api/document-editor";

export function useEditor(room: string, workbook: string, reload: number) {
  return useQuery({
    queryKey: ["document-editor", room, workbook, reload],
    queryFn: ({ signal }) => readEditor(room, workbook, signal),
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
}

export function useSaveEditor(room: string, workbook: string) {
  return useMutation({
    mutationFn: (input: Parameters<typeof saveEditor>[2]) => saveEditor(room, workbook, input),
    gcTime: 0,
    retry: false,
  });
}


export function useDiscardEditor(room: string, workbook: string) {
  return useMutation({
    mutationFn: ({ version, revision }: { version: string; revision: string }) =>
      discardEditor(room, workbook, version, revision),
    gcTime: 0,
    retry: false,
  });
}

export function useWorkspaceWorkbook(onReady: (id: string) => void) {
  return useMutation({
    mutationFn: ({ room, filename }: { room: string; filename: string }) =>
      importWorkspaceWorkbook(room, filename),
    onSuccess: onReady,
    retry: false,
  });
}
