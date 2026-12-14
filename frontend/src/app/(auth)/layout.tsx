import { BookMark, Logo } from "@/components/Logo";

/**
 * The pages a visitor sees without a session: login and registration.
 *
 * From 1024 px the page is two halves: the name and one sentence about the application on the
 * surface colour, and the form on white, starting at the top. Narrower, the first half is a band
 * above the form; on a phone (below 640 px) it is only the logo on white, so the form is reached
 * at once. The phone layout also has a few shapes behind the form in the background.
 */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative isolate flex flex-1 flex-col lg:flex-row">
      {/* Decoration of the phone layout only; from 640 px the page has its two halves. The ring
          and the dot are below the lead and above the field, where neither page has text: the
          lead of the registration page reaches the right edge. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 -z-10 overflow-hidden sm:hidden"
      >
        <span className="bg-accent-softer absolute -top-30 -right-30 size-75 rounded-full" />
        <span className="border-primary/20 absolute top-44 right-7.5 size-11 rounded-full border-[1.5px]" />
        <span className="absolute top-43 right-21.5 size-2.5 rounded-full bg-[#f5b83d]" />
      </div>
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
      {/* The book outline in the corner, on a phone: in the free space below the form, and only
          when that space is tall enough for it, so it never reaches behind the form, whether or
          not an error or the password hint makes the form longer. It starts at the end of the
          form, over the empty bottom padding of <main>. */}
      <div
        aria-hidden="true"
        className="pointer-events-none relative -mt-10 flex-1 overflow-hidden sm:hidden"
      >
        {/* The query container is this inner box and not the flex item itself: Chrome measured a
            flex item that is a size container as shorter than it is, and hid the book always. */}
        <div className="[container-type:size] absolute inset-0">
          <BookMark
            strokeWidth={0.7}
            className="text-accent-soft absolute -right-14 -bottom-10 size-75 -rotate-10 [@container(max-height:15rem)]:hidden"
          />
        </div>
      </div>
    </div>
  );
}
