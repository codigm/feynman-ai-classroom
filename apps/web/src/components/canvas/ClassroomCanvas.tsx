"use client";

import { useCallback, useEffect, useRef } from "react";
import { Tldraw, type Editor, type TLEditorSnapshot } from "tldraw";

export interface NormalizedCanvasShape {
  id: string;
  kind: string;
  label: string;
  x: number;
  y: number;
  w: number;
  h: number;
  from_id?: string;
  to_id?: string;
}

interface ClassroomCanvasProps {
  isPresenter: boolean;
  remoteSnapshot: Record<string, unknown> | null;
  onSyncSnapshot: (
    shapes: NormalizedCanvasShape[],
    tldrawDocument: Record<string, unknown>,
    imageDataUrl?: string,
  ) => void;
}

function extractNormalizedShapes(editor: Editor): NormalizedCanvasShape[] {
  const shapes = editor.getCurrentPageShapes();
  return shapes.map((shape) => {
    const util = editor.getShapeUtil(shape);
    const label = util.getText(shape)?.trim() ?? "";
    const bounds = editor.getShapePageBounds(shape);
    const base: NormalizedCanvasShape = {
      id: shape.id,
      kind: shape.type,
      label,
      x: bounds?.x ?? shape.x,
      y: bounds?.y ?? shape.y,
      w: bounds?.w ?? 0,
      h: bounds?.h ?? 0,
    };

    if (shape.type === "arrow") {
      const bindings = editor.getBindingsFromShape(shape.id, "arrow");
      for (const b of bindings) {
        const props = b.props as { terminal?: string } | undefined;
        if (props?.terminal === "start") base.from_id = b.toId;
        if (props?.terminal === "end") base.to_id = b.toId;
      }
    }
    return base;
  });
}

export function ClassroomCanvas({
  isPresenter,
  remoteSnapshot,
  onSyncSnapshot,
}: ClassroomCanvasProps) {
  const editorRef = useRef<Editor | null>(null);
  const isApplyingRemoteRef = useRef(false);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cleanupListenerRef = useRef<(() => void) | null>(null);

  const scheduleEmit = useCallback(
    (editor: Editor) => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      debounceTimerRef.current = setTimeout(() => {
        void (async () => {
          const shapes = extractNormalizedShapes(editor);
          const snapshot = editor.getSnapshot() as unknown as Record<
            string,
            unknown
          >;
          let imageDataUrl: string | undefined;
          if (shapes.length > 0) {
            const ids = shapes.map((s) => s.id as never);
            for (const scale of [0.45, 0.25]) {
              try {
                const exported = await editor.toImageDataUrl(ids, {
                  format: "png",
                  background: true,
                  scale,
                });
                if (
                  exported.url &&
                  exported.url.startsWith("data:image/png;base64,") &&
                  exported.url.length <= 450_000
                ) {
                  imageDataUrl = exported.url;
                  break;
                }
              } catch {
                // Canvas PNG export may be unavailable in stripped/headless renderers
                break;
              }
            }
          }
          onSyncSnapshot(shapes, snapshot, imageDataUrl);
        })();
      }, 450);
    },
    [onSyncSnapshot],
  );

  const handleMount = useCallback(
    (editor: Editor) => {
      editorRef.current = editor;
      editor.user.updateUserPreferences({ colorScheme: "dark" });
      editor.updateInstanceState({ isReadonly: !isPresenter });

      if (
        remoteSnapshot &&
        !("__cleared_seq" in remoteSnapshot) &&
        Object.keys(remoteSnapshot).length > 0
      ) {
        isApplyingRemoteRef.current = true;
        try {
          editor.loadSnapshot(
            remoteSnapshot as unknown as Partial<TLEditorSnapshot>,
          );
        } finally {
          isApplyingRemoteRef.current = false;
        }
      }

      cleanupListenerRef.current?.();
      cleanupListenerRef.current = editor.store.listen(
        () => {
          if (isApplyingRemoteRef.current) return;
          scheduleEmit(editor);
        },
        { scope: "document", source: "user" },
      );
    },
    [isPresenter, remoteSnapshot, scheduleEmit],
  );

  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;
    editor.updateInstanceState({ isReadonly: !isPresenter });
  }, [isPresenter]);

  useEffect(() => {
    const editor = editorRef.current;
    if (!editor || !remoteSnapshot) return;
    isApplyingRemoteRef.current = true;
    try {
      if ("__cleared_seq" in remoteSnapshot) {
        const ids = Array.from(editor.getCurrentPageShapeIds());
        if (ids.length > 0) {
          editor.deleteShapes(ids);
        }
      } else if (Object.keys(remoteSnapshot).length > 0) {
        editor.loadSnapshot(
          remoteSnapshot as unknown as Partial<TLEditorSnapshot>,
        );
      }
    } finally {
      isApplyingRemoteRef.current = false;
    }
  }, [remoteSnapshot]);

  useEffect(() => {
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
      cleanupListenerRef.current?.();
    };
  }, []);

  return (
    <div className="relative isolate z-0 h-full w-full overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[#11131a]">
      <Tldraw
        licenseKey={process.env.NEXT_PUBLIC_TLDRAW_LICENSE_KEY || undefined}
        onMount={handleMount}
      />
      {!isPresenter ? (
        <div className="pointer-events-none absolute left-1/2 top-space-3 z-[450] -translate-x-1/2 rounded-[var(--radius-full)] border border-[var(--border-subtle)] bg-[var(--surface-panel)]/95 px-space-3 py-1 text-xs text-[var(--text-secondary)] shadow">
          Read-only view · Presenter holds the whiteboard baton
        </div>
      ) : null}
    </div>
  );
}
