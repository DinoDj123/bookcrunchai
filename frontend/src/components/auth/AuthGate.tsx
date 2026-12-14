"use client";

import Link from "next/link";
import { createContext, useContext, useEffect, useState } from "react";

import { Logo } from "@/components/Logo";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, errorMessage, UNAUTHENTICATED_EVENT } from "@/lib/api";
import { getCurrentUser, logOut, type User } from "@/lib/auth";

const UserContext = createContext<User | null>(null);

/** The logged-in user, in any component under the protected layout. */
export function useUser(): User {
  const user = useContext(UserContext);
  if (!user) throw new Error("useUser must be used inside AuthGate");
  return user;
}

/**
 * To the login page with a full page load, not a navigation inside the application. Next.js keeps
 * the pages the user has visited, hidden but as they were left (React Activity, up to three of
 * them); a navigation would keep them for whoever logs in next on this browser, with the open
 * tab, the place in the page and the text of the previous user. A page load drops them all.
 */
function leaveToLogin() {
  window.location.replace("/login");
}

/**
 * Wraps every protected page (section 8.2): asks GET /auth/me who is logged in and shows the
 * page only once the answer is a user. Without a session the visitor goes to /login.
 *
 * This decides only what the browser shows. The data is protected by the API, which checks the
 * session on every request.
 */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Any request refused with 401 ends here: /auth/me below, or a later one when the session
    // has expired (24 hours, no refresh token).
    window.addEventListener(UNAUTHENTICATED_EVENT, leaveToLogin);

    let ignore = false;
    getCurrentUser()
      .then((current) => {
        if (!ignore) setUser(current);
      })
      .catch((caught) => {
        const unauthenticated = caught instanceof ApiError && caught.status === 401;
        if (!ignore && !unauthenticated) setError(errorMessage(caught));
      });

    return () => {
      ignore = true;
      window.removeEventListener(UNAUTHENTICATED_EVENT, leaveToLogin);
    };
  }, []);

  async function handleLogOut() {
    try {
      await logOut();
    } catch {
      // Whatever went wrong, the login page is where the user wants to be.
    }
    leaveToLogin();
  }

  return (
    // The pages of the application lie on the surface colour; their content is in white cards.
    <div className="bg-surface flex flex-1 flex-col">
      <a
        href="#content"
        className="bg-background sr-only z-10 px-3 py-2 focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <header className="bg-background border-b">
        <div className="mx-auto flex w-full max-w-[79rem] items-center justify-between gap-3 px-4 py-3 sm:px-8 sm:py-3.5">
          <Link href="/" className="shrink-0">
            <Logo />
          </Link>
          {user && (
            <div className="flex min-w-0 items-center gap-3">
              {/* The first letter of the email, as a picture of the account; the email itself
                  follows where there is room for it. */}
              <span
                aria-hidden="true"
                className="bg-accent-soft text-primary flex size-8 shrink-0 items-center justify-center rounded-full text-[0.8125rem] font-bold"
              >
                {user.email.charAt(0).toUpperCase()}
              </span>
              <span className="text-muted-foreground hidden truncate text-sm sm:inline">
                {user.email}
              </span>
              <Button
                variant="outline"
                className="h-[2.125rem] px-3 font-semibold"
                onClick={handleLogOut}
              >
                Log out
              </Button>
            </div>
          )}
        </div>
      </header>

      <main
        id="content"
        className="mx-auto w-full max-w-[75rem] flex-1 px-4 pt-4 pb-12 sm:px-8 sm:pt-8 sm:pb-18"
      >
        {user ? (
          <UserContext.Provider value={user}>{children}</UserContext.Provider>
        ) : error ? (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
            <Button
              variant="outline"
              className="text-foreground mt-2 h-9 w-fit px-3.5 font-semibold"
              onClick={() => location.reload()}
            >
              Try again
            </Button>
          </Alert>
        ) : (
          <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading">
            <Skeleton className="bg-border/60 h-8 w-48" />
            <Skeleton className="bg-border/60 h-24 w-full" />
          </div>
        )}
      </main>
    </div>
  );
}
