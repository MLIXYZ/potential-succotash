import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { fetchSession, login, logout, signup } from "../api";
import type { AuthCredentials, User } from "../types";

interface AuthState {
  user: User | null;
  // True only while the first "am I already signed in?" check is running.
  loading: boolean;
  signIn: (creds: AuthCredentials) => Promise<void>;
  signUp: (creds: AuthCredentials) => Promise<void>;
  signOut: () => Promise<void>;
}

// The default is a signed-out, never-loading state. That lets components that
// call useAuth (like the chat header) render fine without a provider, so the
// existing chat tests keep working untouched.
const AuthContext = createContext<AuthState>({
  user: null,
  loading: false,
  signIn: async () => {},
  signUp: async () => {},
  signOut: async () => {},
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // The flag stops a slow response from updating state after unmount, and
    // from a StrictMode double-run applying the first run's stale result.
    let active = true;
    fetchSession().then((u) => {
      if (!active) return;
      setUser(u);
      setLoading(false);
    });
    return () => {
      active = false;
    };
  }, []);

  // Errors are left to propagate so the form can show them next to the fields.
  const signIn = useCallback(async (creds: AuthCredentials) => setUser(await login(creds)), []);
  const signUp = useCallback(async (creds: AuthCredentials) => setUser(await signup(creds)), []);
  const signOut = useCallback(async () => {
    await logout();
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, loading, signIn, signUp, signOut }),
    [user, loading, signIn, signUp, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  return useContext(AuthContext);
}
