"use client";

import { ArrowRight, Eye, EyeOff, Lock, Mail } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, errorMessage } from "@/lib/api";
import { logIn, PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, register } from "@/lib/auth";
import { cn } from "@/lib/utils";

const TEXT = {
  login: {
    title: "Log in",
    lead: "Welcome back to your library.",
    submit: "Log in",
    pending: "Logging in…",
    otherQuestion: "No account yet?",
    otherLabel: "Create an account",
    otherHref: "/register",
  },
  register: {
    title: "Create an account",
    lead: "Your own library of summaries starts here.",
    submit: "Create account",
    pending: "Creating account…",
    otherQuestion: "Already have an account?",
    otherLabel: "Log in",
    otherHref: "/login",
  },
} as const;

function messageFor(error: unknown): string {
  // The API's text for a rejected field is only "Invalid request."
  if (error instanceof ApiError && error.code === "VALIDATION_ERROR") {
    return `Enter a valid email address and a password of ${PASSWORD_MIN_LENGTH} to ${PASSWORD_MAX_LENGTH} characters.`;
  }
  return errorMessage(error);
}

/** The login and registration forms: the same layout, a different endpoint (section 8.1). */
export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [passwordShown, setPasswordShown] = useState(false);
  const text = TEXT[mode];
  const isRegister = mode === "register";

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await (isRegister ? register(email, password) : logIn(email, password));
      router.replace("/");
    } catch (caught) {
      setError(messageFor(caught));
      setPending(false);
    }
  }

  // Fields and the button are 52 px high on a phone and 54 px from 640 px, with 16 px text: large
  // enough to tap, and no zoom on focus in mobile Safari.
  const field = "h-13 px-4 text-base sm:h-[3.375rem] md:text-base";
  // An input is transparent, and on a phone there is decoration behind the form. Not part of
  // `field`: the button uses that too, and the white would replace its blue.
  const input = cn(field, "bg-background pl-12");
  const fieldIcon =
    "text-muted-foreground pointer-events-none absolute top-1/2 left-4 size-5 -translate-y-1/2";

  // On a desktop screen less than 800 px high the spacing is tighter and the heading smaller, so
  // that the form and the card about the demo books fit without scrolling.
  return (
    <div className="flex flex-col gap-6 lg:[@media(max-height:50rem)]:gap-5">
      <div className="flex flex-col gap-2">
        <h1 className="font-serif text-[2.375rem] leading-tight font-semibold -tracking-[0.015em] sm:text-5xl lg:[@media(max-height:50rem)]:text-[2.5rem]">
          {text.title}
        </h1>
        <p className="text-muted-foreground text-[1.0625rem]">{text.lead}</p>
      </div>

      <form onSubmit={submit} className="flex flex-col gap-6 lg:[@media(max-height:50rem)]:gap-4">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="email" className="text-[0.9375rem] leading-normal font-semibold">
            Email
          </Label>
          <div className="relative">
            <Mail aria-hidden="true" className={fieldIcon} />
            <Input
              id="email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className={input}
            />
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="password" className="text-[0.9375rem] leading-normal font-semibold">
            Password
          </Label>
          <div className="relative">
            <Lock aria-hidden="true" className={fieldIcon} />
            <Input
              id="password"
              type={passwordShown ? "text" : "password"}
              autoComplete={isRegister ? "new-password" : "current-password"}
              required
              minLength={isRegister ? PASSWORD_MIN_LENGTH : undefined}
              maxLength={PASSWORD_MAX_LENGTH}
              aria-describedby={isRegister ? "password-hint" : undefined}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className={cn(input, "pr-13")}
            />
            {/* The name is text for screen readers, not an aria-label: "Password" must stay the
                label of the field alone (the end-to-end tests find the field by it). */}
            <button
              type="button"
              aria-pressed={passwordShown}
              aria-controls="password"
              onClick={() => setPasswordShown((shown) => !shown)}
              className="text-muted-foreground hover:bg-surface focus-visible:ring-ring/50 absolute top-1/2 right-1.5 flex size-10 -translate-y-1/2 items-center justify-center rounded-md outline-none focus-visible:ring-3"
            >
              {passwordShown ? (
                <EyeOff aria-hidden="true" className="size-5" />
              ) : (
                <Eye aria-hidden="true" className="size-5" />
              )}
              <span className="sr-only">{passwordShown ? "Hide password" : "Show password"}</span>
            </button>
          </div>
          {isRegister && (
            <p id="password-hint" className="text-muted-foreground text-sm">
              At least {PASSWORD_MIN_LENGTH} characters.
            </p>
          )}
        </div>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <Button type="submit" disabled={pending} className={cn(field, "mt-1 gap-2 font-semibold")}>
          {pending ? text.pending : text.submit}
          {!pending && <ArrowRight aria-hidden="true" className="size-4.5" />}
        </Button>
      </form>

      <p className="text-muted-foreground border-t pt-6 text-base lg:[@media(max-height:50rem)]:pt-5">
        {text.otherQuestion}{" "}
        <Link href={text.otherHref} className="text-primary underline underline-offset-4">
          {text.otherLabel}
        </Link>
      </p>

      {/* Three small covers and a sentence about the demo library; not shown on a phone. The
          titles are those of the demo seed (backend/app/worker/demo_seed.py). */}
      <div className="bg-surface mt-4 hidden items-center gap-4 rounded-lg px-4 py-3.5 sm:flex lg:[@media(max-height:50rem)]:mt-1">
        <span aria-hidden="true" className="relative h-16 w-22 shrink-0">
          <span className="bg-foreground border-surface absolute top-1 left-0 h-14 w-9.5 -rotate-8 rounded border-[1.5px]" />
          <span className="bg-primary border-surface absolute top-1 left-6 h-14 w-9.5 rounded border-[1.5px]" />
          <span className="bg-accent-soft border-surface absolute top-1 left-12 h-14 w-9.5 rotate-8 rounded border-[1.5px]" />
        </span>
        <div className="flex flex-col gap-0.5">
          <h2 className="font-serif text-base leading-5 font-semibold">
            Three demo books are waiting inside
          </h2>
          <p className="text-muted-foreground text-[0.8125rem] leading-[1.125rem]">
            Pride and Prejudice, The Prince and Meditations are already processed, so you can try
            the summary and questions right away.
          </p>
        </div>
      </div>
    </div>
  );
}
