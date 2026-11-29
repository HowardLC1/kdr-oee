import { useEffect, useLayoutEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { TOUR_BUDGET_S, TOUR_STEPS } from "./steps";
import { useTour } from "./store";

interface Box { top: number; left: number; width: number; height: number }

const PAD = 6;
const CARD_W = 380;
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Guided 3-minute jury tour: navigates between screens, highlights anchors, keeps time. */
export function TourOverlay() {
  const { active, index, startedAt, next, prev, stop, go } = useTour();
  const step = TOUR_STEPS[index];
  const navigate = useNavigate();
  const location = useLocation();
  const [box, setBox] = useState<Box | null>(null);
  const [elapsed, setElapsed] = useState(0);

  // Navigate to the route the step needs.
  useEffect(() => {
    if (!active) return;
    if (location.pathname + location.search !== step.route) navigate(step.route);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, index]);

  // Find the target (it may appear after data loads), scroll to it and keep tracking its position.
  useLayoutEffect(() => {
    if (!active || !step.target) {
      setBox(null);
      return;
    }
    let scrolled = false;
    const measure = () => {
      const el = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
      if (!el) {
        setBox(null);
        return;
      }
      if (!scrolled) {
        el.scrollIntoView({ block: "center", behavior: "smooth" });
        scrolled = true;
      }
      const r = el.getBoundingClientRect();
      setBox({ top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: r.height + PAD * 2 });
    };
    measure();
    const timer = window.setInterval(measure, 250);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [active, index, step.target]);

  useEffect(() => {
    if (!active || !startedAt) return;
    const t = window.setInterval(() => setElapsed((Date.now() - startedAt) / 1000), 500);
    return () => window.clearInterval(t);
  }, [active, startedAt]);

  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest("input, textarea, select");
      if (e.key === "Escape") stop();
      else if (!typing && e.key === "ArrowRight") next();
      else if (!typing && e.key === "ArrowLeft") prev();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, next, prev, stop]);

  if (!active) return null;

  const vw = window.innerWidth;
  const vh = window.innerHeight;
  let cardStyle: React.CSSProperties;
  if (box) {
    const below = box.top + box.height + 12;
    const fitsBelow = below + 240 < vh;
    const fitsRight = box.left + box.width + 16 + CARD_W < vw && box.width < vw * 0.55;
    const fitsLeft = box.left - 16 - CARD_W > 12;
    const sideTop = Math.max(12, Math.min(box.top, vh - 300));
    if (fitsRight) cardStyle = { top: sideTop, left: box.left + box.width + 16 };
    else if (fitsLeft) cardStyle = { top: sideTop, left: box.left - 16 - CARD_W };
    else if (fitsBelow) cardStyle = { top: below, left: Math.max(12, Math.min(box.left, vw - CARD_W - 12)) };
    else cardStyle = { top: Math.max(12, box.top - 252), left: Math.max(12, Math.min(box.left, vw - CARD_W - 12)) };
  } else {
    cardStyle = { top: vh / 2 - 120, left: vw / 2 - CARD_W / 2 };
  }
  const over = elapsed > TOUR_BUDGET_S;

  return (
    <div className="tour" aria-live="polite">
      {box ? <div className="tour__spot" style={box} /> : <div className="tour__dim" />}
      <div className="tour__card" style={{ ...cardStyle, width: CARD_W }} role="dialog" aria-label={step.title}>
        <div className="tour__meta">
          <span className="chip">{step.time}</span>
          <span className={`tour__timer ${over ? "neg" : ""}`}>{mmss(elapsed)} / {mmss(TOUR_BUDGET_S)}</span>
          <button type="button" className="btn btn--ghost" onClick={stop} aria-label="Закрыть тур">✕</button>
        </div>
        <h3>{step.title}</h3>
        <p>{step.body}</p>
        {step.hint && <p className="muted small">{step.hint}</p>}
        <div className="tour__progress" aria-label={`Шаг ${index + 1} из ${TOUR_STEPS.length}`}>
          {TOUR_STEPS.map((s, i) => (
            <button key={s.id} type="button" className={i === index ? "is-active" : i < index ? "is-done" : ""}
                    onClick={() => go(i)} aria-label={`Шаг ${i + 1}: ${s.title}`} />
          ))}
        </div>
        <div className="actions">
          <button type="button" className="btn" disabled={index === 0} onClick={prev}>← Назад</button>
          <button type="button" className="btn btn--primary" onClick={next}>
            {index === TOUR_STEPS.length - 1 ? "Завершить" : "Далее →"}
          </button>
          <span className="muted small">{index + 1} / {TOUR_STEPS.length} · ←/→, Esc</span>
        </div>
      </div>
    </div>
  );
}
