import { useEffect, useRef } from "react";
import * as monaco from "monaco-editor/editor/editor.api.js";
import Worker from "monaco-editor/editor/editor.worker.js?worker";
globalThis.MonacoEnvironment = { getWorker: () => new Worker() };
export default function Editor({
  value,
  onChange,
  readOnly = false,
}: {
  value: string;
  onChange?: (v: string) => void;
  readOnly?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null),
    instance = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  const callback = useRef(onChange);
  callback.current = onChange;
  useEffect(() => {
    const e = monaco.editor.create(host.current!, {
      value,
      readOnly,
      automaticLayout: true,
      minimap: { enabled: false },
      fontSize: 13,
      scrollBeyondLastLine: false,
      wordWrap: "on",
      ariaLabel: "Unified diff",
      padding: { top: 12 },
    });
    instance.current = e;
    const listener = e.onDidChangeModelContent(() =>
      callback.current?.(e.getValue()),
    );
    return () => {
      listener.dispose();
      const model = e.getModel();
      e.dispose();
      model?.dispose();
      instance.current = null;
    };
  }, [readOnly]);
  useEffect(() => {
    if (instance.current && instance.current.getValue() !== value)
      instance.current.setValue(value);
  }, [value]);
  return <div ref={host} className="code-surface" />;
}
