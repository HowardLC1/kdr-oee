import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { FormEvent, ReactNode } from "react";
import { apiPost } from "../../api/client";

export const read = (data: FormData, field: string) => String(data.get(field) ?? "").trim();
export const number = (data: FormData, field: string) => Number(read(data, field));
export function plantTimestamp(data: FormData, field: string) {
  const value = read(data, field);
  return value + (value.length === 16 ? ":00" : "") + "+05:00";
}

export function Moment({ label, name, start }: { label: string; name: string; start: string }) {
  return <label className="field-inline">{label}<input name={name} className="input" type="datetime-local" step="1" required defaultValue={start.slice(0, 19)} /></label>;
}

export function SaveForm({ path, payload, children, label, disabled = false }: {
  path: string | ((fields: FormData) => string);
  payload: (fields: FormData) => object;
  children: ReactNode;
  label: string;
  disabled?: boolean;
}) {
  const qc = useQueryClient();
  const mutation = useMutation({
    mutationFn: (data: FormData) => apiPost(typeof path === "string" ? path : path(data), payload(data)),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["tooling"] });
      if (typeof path === "string" && path.endsWith("/quality-summary")) {
        for (const key of ["shift", "shifts", "overview", "analytics", "audit"]) {
          void qc.invalidateQueries({ queryKey: [key] });
        }
      }
    },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    mutation.mutate(new FormData(e.currentTarget));
  }
  return <form className="tool-form" onSubmit={submit}>
    <div className="actions form-actions">{children}<button className="btn btn--primary" disabled={disabled || mutation.isPending}>{label}</button></div>
    {mutation.error && <p className="error" role="alert">{mutation.error.message}</p>}
    {mutation.isSuccess && <p className="pos" role="status">Сохранено.</p>}
  </form>;
}
