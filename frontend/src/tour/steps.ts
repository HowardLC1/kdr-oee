// "Тур для жюри (3 мин)" — follows the defence script from the case booklet (p. 14).

export interface TourStep {
  id: string;
  time: string; // planned moment in the 3-minute script
  title: string;
  body: string;
  route: string; // pathname + search the step needs
  target?: string; // data-tour anchor to highlight
  hint?: string; // what the presenter should click
}

export const TOUR_BUDGET_S = 180;

export const TOUR_STEPS: TourStep[] = [
  {
    id: "kpi", time: "0:00", route: "/shift/TPA-01/S01", target: "kpi",
    title: "Отчёт смены S01",
    body: "План 1 500 годных корпусов, ОТК принял 1 368, недовыпуск 132, брак 72. OEE 76 % и три составляющие — сразу на первом экране.",
  },
  {
    id: "oee", time: "0:10", route: "/shift/TPA-01/S01", target: "oee-calc",
    title: "Почему OEE = 76 %",
    body: "Доступность 400 / 450 мин = 88,89 %. Производительность 1 440 шт. × 15 с = 21 600 с из 24 000 с работы = 90 %. Качество 1 368 / 1 440 = 95 %.",
  },
  {
    id: "waterfall", time: "0:20", route: "/shift/TPA-01/S01", target: "waterfall",
    title: "Где потерялись 132 корпуса",
    body: "1 800 → 1 600 → 1 440 → 1 368: 200 шт. съели остановки, 160 — медленные циклы, 72 — брак. План уже включал запас 300, поэтому 432 − 300 = 132.",
  },
  {
    id: "ai", time: "0:30", route: "/shift/TPA-01/S01?stop=S01-D0", target: "ai-output",
    title: "Остановка 09:40 и вывод модели",
    body: "Модель видит обе записи: контроллер «падение давления в контуре» и мастер «устранили течь» → «поломка». Длительность 30 мин — по интервалу STOP.",
    hint: "Можно нажать «Запустить модель заново» — видно провайдера и время ответа.",
  },
  {
    id: "decision", time: "0:45", route: "/shift/TPA-01/S01?stop=S01-D0", target: "decision",
    title: "Мастер меняет категорию",
    body: "Нажмите «Исправить» → «иное» → «Сохранить категорию», затем обновите страницу (F5) — выбор сохранён, рядом видно, что предлагала модель.",
  },
  {
    id: "reasons", time: "0:55", route: "/shift/TPA-01/S01?stop=S01-D0", target: "reasons",
    title: "Минуты по причинам пересчитаны",
    body: "30 мин «иное» + 20 мин «ожидание сырья» = 50 мин простоя. OEE остаётся 76 % — категория не меняет время.",
  },
  {
    id: "live", time: "1:05", route: "/live", target: "live-controls",
    title: "Живая смена: эмулятор ТПА-01",
    body: "Ускоренный повтор S01: состояния, циклы и сообщения проходят через тот же обработчик, что и CSV. Нажмите «Пуск», затем «Перейти к 14:05».",
  },
  {
    id: "forecast", time: "1:20", route: "/live", target: "forecast",
    title: "Сколько времени осталось на реакцию",
    body: "В 14:05 станок стоит с 14:00. Сдвиньте пуск с 14:10 на 14:20 — предел по нормативу падает на 40 корпусов, до плана не хватит минимум 20.",
  },
  {
    id: "material", time: "1:40", route: "/live", target: "material-request",
    title: "Заявка на гранулу складу",
    body: "Мастер создаёт заявку, кладовщик указывает время подачи и отмечает доставку — система считает ожидание и задержку.",
  },
  {
    id: "recount", time: "1:55", route: "/analytics?tab=losses", target: "cluster-recount",
    title: "Повторяющаяся потеря внутри «иного»",
    body: "«Пересчитывали тару по просьбе ОТК» на TPA-02: 4 записи, 90 из 189 мин (47,6 %). Мастер подтверждает всё разом, начальник цеха запускает проверку улучшения (PDCA).",
  },
  {
    id: "plan", time: "2:20", route: "/analytics?tab=plan", target: "plan-by-day",
    title: "Скрытый дефицит по изделию",
    body: "2 ноября участок в сумме +29, но корпусов не хватило 53 (S03), а крышек выпустили на 82 больше (S04). Плановик сразу видит, какую позицию довыпустить.",
  },
  {
    id: "pilot", time: "2:40", route: "/pilot", target: "pilot-diagram",
    title: "Пилот в Raduga KDR: TPA-01",
    body: "Haida HDX / YJT2000 → EUROMAP 77 (OPC UA) → наша OEE-система → 1С:ERP. Старт — с согласованных CSV, затем онлайн-поток.",
  },
  {
    id: "metrics", time: "2:50", route: "/pilot", target: "pilot-metrics",
    title: "Как измерим эффект",
    body: "Время до подтверждённой сводки, реакция на запрос сырья, минуты ожидания на смену, доля принятых предложений ИИ и доля спорных случаев.",
  },
  {
    id: "backup", time: "3:00", route: "/shift/TPA-02/S04?stop=S04-D2", target: "stop-card",
    title: "Для вопросов: конфликт причин S04",
    body: "Контроллер — защита гидронасоса, мастер — ожидание материала. Модель не угадывает, а задаёт вопрос: карточка «Требует уточнения». Также S10 — 100 мин без связи, отчёт «Предварительно».",
  },
];
