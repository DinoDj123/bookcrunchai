import { Logo } from "@/components/Logo";

/**
 * The pages a visitor sees without a session: login and registration.
 *
 * From 1024 px the page is two halves: the name and one sentence about the application on the
 * surface colour, and the form on white, starting at the top. Narrower, the first half is a band
 * above the form; on a phone (below 640 px) it is only the logo on white, so the form is reached
 * at once.
 */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-1 flex-col lg:flex-row">
      <div className="sm:bg-surface flex flex-col gap-8 px-5 py-4 sm:px-8 sm:py-10 lg:flex-1 lg:justify-between lg:gap-12 lg:px-18 lg:py-14">
        <Logo />
        <p className="hidden max-w-[36rem] font-serif text-3xl leading-tight -tracking-[0.01em] sm:block lg:text-[2.5rem] lg:leading-[1.25]">
          Upload a book, read its summary in five minutes, and ask it questions. Every answer points
          to the passage it came from.
        </p>
        {/* With the logo above, keeps the sentence in the middle of the half. */}
        <div className="hidden lg:block" />
      </div>
      <main className="flex justify-center px-5 pt-7 pb-10 sm:px-8 sm:py-10 lg:flex-1 lg:px-14 lg:py-13">
        <div className="w-full max-w-[27.5rem]">{children}</div>
      </main>
    </div>
  );
}
