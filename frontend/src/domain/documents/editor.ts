import { useMutation, useQuery } from "@tanstack/react-query";
import { readEditor, saveEditor } from "@/api/document-editor";

export function useEditor(room: string, workbook: string) {
  return useQuery({
    queryKey: ["document-editor", room, workbook],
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
