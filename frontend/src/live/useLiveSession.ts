import { useCallback, useEffect, useRef, useState } from "react";
import { apiSend } from "../api/client";
import type { LiveSnapshot } from "../api/types";

type ConnState = "connecting" | "open" | "error";

/** Creates an emulator session, subscribes to its SSE stream and exposes controls. */
export function useLiveSession(machineId: string, shiftId: string, initialSpeed = 60) {
  const [snapshot, setSnapshot] = useState<LiveSnapshot | null>(null);
  const [conn, setConn] = useState<ConnState>("connecting");
  const [error, setError] = useState<string | null>(null);
  const sessionId = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let source: EventSource | null = null;
    setConn("connecting");
    apiSend<LiveSnapshot>("POST", "/api/live/sessions", {
      machine_id: machineId,
      shift_id: shiftId,
      speed: initialSpeed,
    })
      .then((snap) => {
        if (cancelled) {
          void apiSend("DELETE", `/api/live/sessions/${snap.session_id}`).catch(() => undefined);
          return;
        }
        sessionId.current = snap.session_id;
        setSnapshot(snap);
        source = new EventSource(`/api/live/sessions/${snap.session_id}/stream`);
        source.addEventListener("open", () => setConn("open"));
        source.addEventListener("snapshot", (ev) => setSnapshot(JSON.parse((ev as MessageEvent<string>).data)));
        source.addEventListener("error", () => setConn("error"));
      })
      .catch((e: Error) => {
        setConn("error");
        setError(e.message);
      });
    return () => {
      cancelled = true;
      source?.close();
      if (sessionId.current) {
        void apiSend("DELETE", `/api/live/sessions/${sessionId.current}`).catch(() => undefined);
        sessionId.current = null;
      }
    };
  }, [machineId, shiftId, initialSpeed]);

  const control = useCallback(async (body: { action: string; t?: string; speed?: number }) => {
    if (!sessionId.current) return;
    try {
      setSnapshot(await apiSend<LiveSnapshot>("POST", `/api/live/sessions/${sessionId.current}/control`, body));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  return {
    snapshot,
    conn,
    error,
    play: () => control({ action: "play" }),
    pause: () => control({ action: "pause" }),
    seek: (t: string) => control({ action: "seek", t }),
    /** Jump and stop there — used for the demo moment 14:05. */
    jumpAndPause: async (t: string) => {
      await control({ action: "seek", t });
      await control({ action: "pause" });
    },
    setSpeed: (speed: number) => control({ action: "speed", speed }),
  };
}
