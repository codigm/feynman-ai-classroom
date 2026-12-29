"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useAuth } from "@clerk/nextjs";
import {
  DEFAULT_IDENTITY,
  loadDevIdentity,
  saveDevIdentity,
  setAuthTokenGetter,
} from "@/lib/api";
import type { DevIdentity, UserRole } from "@/lib/contracts";

export interface AppAuthContextValue {
  identity: DevIdentity;
  authReady: boolean;
  isAuthenticated: boolean;
  clerkEnabled: boolean;
  setDevIdentity: (next: DevIdentity) => void;
}

const AppAuthContext = createContext<AppAuthContextValue>({
  identity: DEFAULT_IDENTITY,
  authReady: false,
  isAuthenticated: false,
  clerkEnabled: false,
  setDevIdentity: () => undefined,
});

function normalizeRole(raw: string | null | undefined): UserRole {
  const val = (raw ?? "teacher").toLowerCase();
  if (val === "student" || val === "peer_student") return val;
  return "teacher";
}

export function ClerkAppAuthProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const { isLoaded, isSignedIn, userId, orgId, orgRole, getToken } = useAuth();
  const [bridgeReady, setBridgeReady] = useState(false);

  useEffect(() => {
    setAuthTokenGetter(() => getToken());
    setBridgeReady(true);
    return () => {
      setAuthTokenGetter(null);
      setBridgeReady(false);
    };
  }, [getToken]);

  const identity = useMemo<DevIdentity>(() => {
    if (!isLoaded || !isSignedIn || !userId) {
      return { userId: "", workspaceId: "", role: "teacher" };
    }
    return {
      userId,
      workspaceId: orgId || `ws_${userId}`,
      role: normalizeRole(orgRole),
    };
  }, [isLoaded, isSignedIn, userId, orgId, orgRole]);

  const value = useMemo<AppAuthContextValue>(
    () => ({
      identity,
      authReady: Boolean(isLoaded && bridgeReady),
      isAuthenticated: Boolean(isLoaded && isSignedIn && userId),
      clerkEnabled: true,
      setDevIdentity: () => undefined,
    }),
    [identity, isLoaded, bridgeReady, isSignedIn, userId],
  );

  return (
    <AppAuthContext.Provider value={value}>{children}</AppAuthContext.Provider>
  );
}

export function DevAppAuthProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [identity, setIdentity] = useState<DevIdentity>(DEFAULT_IDENTITY);
  const [authReady, setAuthReady] = useState(false);

  useEffect(() => {
    setAuthTokenGetter(null);
    setIdentity(loadDevIdentity());
    setAuthReady(true);
  }, []);

  const setDevIdentity = useCallback((next: DevIdentity) => {
    setIdentity(next);
    saveDevIdentity(next);
  }, []);

  const value = useMemo<AppAuthContextValue>(
    () => ({
      identity,
      authReady,
      isAuthenticated: authReady,
      clerkEnabled: false,
      setDevIdentity,
    }),
    [identity, authReady, setDevIdentity],
  );

  return (
    <AppAuthContext.Provider value={value}>{children}</AppAuthContext.Provider>
  );
}

export function useAppIdentity(): AppAuthContextValue {
  return useContext(AppAuthContext);
}
