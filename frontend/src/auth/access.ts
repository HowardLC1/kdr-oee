import { createContext, useContext } from "react";

export type Identity = {
  username: string;
  name: string;
  role: string;
  role_label: string;
  permissions: string[];
  demo: boolean;
};

export const IdentityContext = createContext<Identity | null>(null);

export function useIdentity() {
  const identity = useContext(IdentityContext);
  if (!identity) throw new Error("Сеанс пользователя не загружен");
  return identity;
}

export function useCan(permission: string) {
  return useIdentity().permissions.includes(permission);
}
