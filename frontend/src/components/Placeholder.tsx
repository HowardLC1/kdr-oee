import type { ReactNode } from "react";

export function Placeholder({ title, phase, children }: { title: string; phase: string; children?: ReactNode }) {
  return (
    <section className="placeholder">
      <h1>{title}</h1>
      <p className="muted">Экран будет реализован на этапе {phase}.</p>
      {children}
    </section>
  );
}
