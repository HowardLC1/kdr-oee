import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiGet, apiPost } from "../api/client";
import type { Identity } from "./access";

export function LoginPage({ onLogin }: { onLogin: (user: Identity) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const options = useQuery({
    queryKey: ["login-options"],
    queryFn: () => apiGet<{demo_roles: Record<string, string>}>("/api/auth/options"),
  });
  const login = useMutation({
    mutationFn: (role?: string) => role
      ? apiPost<Identity>("/api/auth/demo", { role })
      : apiPost<Identity>("/api/auth/login", { username, password }),
    onSuccess: onLogin,
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    login.mutate(undefined);
  }
  const roles = Object.entries(options.data?.demo_roles ?? {});
  return (
    <main className="login">
      <section className="login__main">
        <span className="wordmark"><i>K</i> KDR <b>OEE</b></span>
        <div>
          <h1>Диспетчер<br />производства</h1>
          <p className="muted">Raduga KDR / Арида</p>
        </div>
        <form className="login__form" onSubmit={submit}>
          <label>Логин<input className="input" autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)} /></label>
          <label>Пароль<input className="input" type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></label>
          <button className="btn btn--primary" disabled={login.isPending}>Войти</button>
        </form>
        {login.error && <p className="error" role="alert">{login.error.message}</p>}
        {roles.length > 0 && (
          <section className="login__demo">
            <h2>Демонстрационный вход</h2>
            <div className="actions">
              {roles.map(([role, label]) => <button key={role} className="btn" type="button" disabled={login.isPending} onClick={() => login.mutate(role)}>{label}</button>)}
            </div>
          </section>
        )}
      </section>
      <div className="login__art" aria-hidden="true" />
    </main>
  );
}
