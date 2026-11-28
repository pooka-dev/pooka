"use client";

import { useCallback, useEffect, useRef, useState } from "react";

interface UseWebSocketOptions {
  url: string;
  /** WebSocket subprotocols (e.g. ["access_token.<jwt>", "chat"]) */
  protocols?: string[];
  onMessage?: (event: MessageEvent) => void;
  onOpen?: () => void;
  onClose?: (event: CloseEvent) => void;
  onError?: (error: Event) => void;
  reconnect?: boolean;
  reconnectInterval?: number;
  maxReconnectAttempts?: number;
}

// Retrying auth or policy failures can trigger Firefox's reconnect throttle.
const NO_RETRY_CLOSE_CODES = new Set([1000, 1001, 1005, 1008, 4001, 4401, 4403]);

const sigOf = (url: string, protocols?: string[]) =>
  JSON.stringify({ url, protocols: protocols ?? null });

// Detach handlers so intentional teardown cannot trigger recovery.
function silentClose(ws: WebSocket) {
  ws.onopen = null;
  ws.onmessage = null;
  ws.onclose = null;
  ws.onerror = null;
  try {
    ws.close();
  } catch {
  }
}

export function useWebSocket({
  url,
  protocols,
  onMessage,
  onOpen,
  onClose,
  onError,
  reconnect = true,
  reconnectInterval = 1500,
  maxReconnectAttempts = 8,
}: UseWebSocketOptions) {
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const wsSigRef = useRef<string | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  // Defer close so a StrictMode remount can reuse a connecting socket.
  const closeTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const reconnectAttemptsRef = useRef(0);
  const shouldReconnectRef = useRef(false);

  const onMessageRef = useRef(onMessage);
  const onOpenRef = useRef(onOpen);
  const onCloseRef = useRef(onClose);
  const onErrorRef = useRef(onError);

  useEffect(() => {
    onMessageRef.current = onMessage;
    onOpenRef.current = onOpen;
    onCloseRef.current = onClose;
    onErrorRef.current = onError;
  }, [onMessage, onOpen, onClose, onError]);

  const connect = useCallback(() => {
    if (closeTimeoutRef.current) {
      clearTimeout(closeTimeoutRef.current);
      closeTimeoutRef.current = null;
    }

    const sig = sigOf(url, protocols);
    const live = wsRef.current;

    if (
      live &&
      wsSigRef.current === sig &&
      (live.readyState === WebSocket.OPEN || live.readyState === WebSocket.CONNECTING)
    ) {
      shouldReconnectRef.current = true;
      return;
    }

    if (live) {
      silentClose(live);
      wsRef.current = null;
    }

    shouldReconnectRef.current = true;
    const ws =
      protocols && protocols.length > 0 ? new WebSocket(url, protocols) : new WebSocket(url);
    wsRef.current = ws;
    wsSigRef.current = sig;

    ws.onopen = () => {
      setIsConnected(true);
      reconnectAttemptsRef.current = 0;
      onOpenRef.current?.();
    };

    ws.onmessage = (event) => {
      onMessageRef.current?.(event);
    };

    ws.onclose = (event) => {
      setIsConnected(false);

      if (!shouldReconnectRef.current) return;

      onCloseRef.current?.(event);

      if (NO_RETRY_CLOSE_CODES.has(event.code)) return;

      if (reconnect && reconnectAttemptsRef.current < maxReconnectAttempts) {
        const delay = Math.min(reconnectInterval * 2 ** reconnectAttemptsRef.current, 15000);
        reconnectTimeoutRef.current = setTimeout(() => {
          reconnectAttemptsRef.current += 1;
          connect();
        }, delay);
      }
    };

    ws.onerror = (error) => {
      onErrorRef.current?.(error);
    };
  }, [url, protocols, reconnect, reconnectInterval, maxReconnectAttempts]);

  const disconnect = useCallback(() => {
    shouldReconnectRef.current = false;
    reconnectAttemptsRef.current = 0;
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }

    const ws = wsRef.current;
    if (!ws) return;

    if (closeTimeoutRef.current) clearTimeout(closeTimeoutRef.current);
    closeTimeoutRef.current = setTimeout(() => {
      closeTimeoutRef.current = null;
      if (wsRef.current === ws) {
        wsRef.current = null;
        wsSigRef.current = null;
      }
      silentClose(ws);
    }, 150);
  }, []);

  const sendMessage = useCallback((data: string | object) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      const message = typeof data === "string" ? data : JSON.stringify(data);
      wsRef.current.send(message);
    }
  }, []);

  useEffect(() => {
    return () => {
      disconnect();
    };
  }, [disconnect]);

  return {
    isConnected,
    connect,
    disconnect,
    sendMessage,
  };
}
