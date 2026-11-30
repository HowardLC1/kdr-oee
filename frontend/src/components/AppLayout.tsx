import { useState } from "react";
import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useHealth } from "../api/hooks";
import { ApiError, apiGet, apiPost } from "../api/client";
import { IdentityContext, type Identity } from "../auth/access";
import { LoginPage } from "../auth/LoginPage";
import { NAV_ITEMS, ROLE_HOME } from "../nav";
import { useTour } from "../tour/store";
import { TourOverlay } from "../tour/TourOverlay";
import { Icon } from "./Icon";

const SESSION_KEY = ["auth-session"];

function HealthBadge() {
  const { data, isError, isLoading } = useHealth();
  if (isLoading) return <span className="connection">Проверка API…</span>;
  if (isError || !data) return <span className="connection error">API недоступен</span>;
  return <span className="connection"><i />{data.ai_provider === "llm" ? "LLM подключена" : "Локальная модель"}</span>;
}

export function AppLayout() {
  const qc = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const [menu, setMenu] = useState(false);
  const startTour = useTour(s => s.start);
  const stopTour = useTour(s => s.stop);
  const session = useQuery({
    queryKey: SESSION_KEY,
    queryFn: async () => {
      try {
        return await apiGet<Identity>("/api/auth/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 0, retry: false, refetchOnWindowFocus: true,
  });
  function setIdentity(user: Identity | null) {
    stopTour();
    setMenu(false);
    qc.removeQueries({ predicate: query => query.queryKey[0] !== SESSION_KEY[0] });
    qc.setQueryData(SESSION_KEY, user);
  }
  // After login or a role switch: open the same section if the new role may see it, else the role's home page.
  function enter(nextUser: Identity) {
    setIdentity(nextUser);
    const destination = NAV_ITEMS.find(item => location.pathname === item.path || location.pathname.startsWith(item.path + "/"));
    if (!destination?.access.some(permission => nextUser.permissions.includes(permission))) {
      navigate(ROLE_HOME[nextUser.role], { replace: true });
    }
  }
  const logout = useMutation({ mutationFn: () => apiPost("/api/auth/logout"), onSuccess: () => setIdentity(null) });
  const switchRole = useMutation({
    mutationFn: (role: string) => apiPost<Identity>("/api/auth/demo", { role }),
    onSuccess: enter,
  });
  const demoRoles = useQuery({
    queryKey: ["login-options"],
    queryFn: () => apiGet<{ demo_roles: Record<string, string> }>("/api/auth/options"),
    enabled: Boolean(session.data?.demo),
  });
  const user = session.data;
  if (session.isError) return <main className="session-loading"><p className="error">Система недоступна. {session.error.message}</p><button className="btn" onClick={() => void session.refetch()}>Повторить</button></main>;
  if (user === undefined) return <main className="session-loading">Проверка сеанса…</main>;
  if (!user) return <LoginPage onLogin={enter} />;

  const home = ROLE_HOME[user.role];
  const nav = NAV_ITEMS.filter(item => item.access.some(p => user.permissions.includes(p)));
  const section = NAV_ITEMS.find(item => location.pathname === item.path || location.pathname.startsWith(item.path + "/"));
  const permitted = section && nav.includes(section);
  const root = location.pathname === "/";
  return (
    <IdentityContext.Provider value={user}>
      <div className="app">
        <aside className={`sidebar ${menu ? "sidebar--open" : ""}`}>
          <Link to={home} className="wordmark" onClick={() => setMenu(false)}><i>K</i> <span>KDR <b>OEE</b></span></Link>
          <nav className="app__nav" aria-label="Основное меню">
            {nav.map(item => (
              <NavLink key={item.path} to={item.path} onClick={() => setMenu(false)}>
                <Icon name={item.icon} />{item.label}
              </NavLink>
            ))}
          </nav>
          <span className="sidebar__plant">Raduga KDR<span>Петропавловск</span></span>
        </aside>
        <div className="app__workspace">
          <header className="app__header">
            <div className="header-title">
              <button type="button" className="btn btn--ghost mobile-nav" aria-label="Меню" aria-expanded={menu} onClick={() => setMenu(!menu)}><Icon name="menu" /></button>
              <span>{section?.label ?? "Рабочее пространство"}</span>
            </div>
            <div className="app__right">
              {user.permissions.includes("review:read") && <HealthBadge />}
              {user.role === "director" && <button type="button" className="btn btn--accent tour-button" onClick={startTour}>▶ Тур для жюри (3 мин)</button>}
              {user.demo && demoRoles.data ? (
                // Demo: switch roles in place (master, director, warehouse…) — no logout, no password.
                <label className="profile">
                  <span className="profile__avatar">{user.name.trim()[0]}</span>
                  <select className="select select--sm" aria-label="Роль" value={user.role} disabled={switchRole.isPending}
                          onChange={e => switchRole.mutate(e.target.value)}>
                    {Object.entries(demoRoles.data.demo_roles).map(([role, label]) => <option key={role} value={role}>{label}</option>)}
                  </select>
                </label>
              ) : (
                <div className="profile"><span className="profile__avatar">{user.name.trim()[0]}</span><span>{user.name}{!user.demo && <small>{user.role_label}</small>}</span></div>
              )}
              <button type="button" className="btn btn--ghost" onClick={() => logout.mutate()} disabled={logout.isPending} title="Выйти" aria-label="Выйти"><Icon name="logout" /></button>
            </div>
          </header>
          <main className="app__main">
            {logout.error && <p className="error" role="alert">{logout.error.message}</p>}
            {switchRole.error && <p className="error" role="alert">{switchRole.error.message}</p>}
            {root || !section ? <Navigate to={home} replace /> : permitted ? <Outlet /> : (
              <div className="page"><h1>Раздел недоступен</h1><p>Роль «{user.role_label}» не имеет доступа к этому разделу.</p><Link to={home}>Открыть рабочий раздел</Link></div>
            )}
          </main>
        </div>
        {user.role === "director" && <TourOverlay />}
      </div>
    </IdentityContext.Provider>
  );
}
