import { DemoBooksCard } from "@/components/auth/DemoBooksCard";
import { BookMark, Logo } from "@/components/Logo";

/**
 * The pages a visitor sees without a session: login and registration.
 *
 * From 1024 px the page is two halves: the name, one sentence about the application and a card
 * about the demo books on the surface colour, and the form on white, starting at the top. The card
 * is in that half so that the whole page fits on a laptop screen without scrolling; from 640 to
 * 1023 px it is below the form. Narrower, the first half is a band
 * above the form; on a phone (below 640 px) it is only the logo on white, so the form is reached
 * at once. The phone layout has a few shapes behind the form in the background, and from 1024 px
 * the surface half has larger ones.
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
      <div className="sm:bg-surface flex flex-col gap-8 px-5 py-4 sm:px-8 sm:py-10 lg:relative lg:isolate lg:flex-1 lg:gap-10 lg:overflow-hidden lg:px-18 lg:py-14">
        {/* Decoration of the desktop layout: it lives in the surface half. On the surface colour
            the circle is accent-soft; accent-softer would not show. Below 1280 px the half is
            narrower and the shapes are about three quarters of their size, so that the circle
            stays clear of the logo and the ring clear of the sentence. On a short screen (below 736 px)
            the circle, the ring and the dot are higher, above the sentence. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 -z-10 hidden lg:block"
        >
          <span className="bg-accent-soft absolute -top-27 -right-23 size-80 rounded-full xl:-top-35 xl:-right-30 xl:size-105 [@media(max-height:46rem)]:-top-38 xl:[@media(max-height:46rem)]:-top-50" />
          <span className="border-primary/25 absolute top-43 right-16 size-12 rounded-full border-[1.5px] xl:top-56.5 xl:right-21 xl:size-16 [@media(max-height:46rem)]:top-32 xl:[@media(max-height:46rem)]:top-41.5" />
          <span className="absolute top-37 right-41 size-3 rounded-full bg-[#f5b83d] xl:top-49 xl:right-54 xl:size-3.5 [@media(max-height:46rem)]:top-26 xl:[@media(max-height:46rem)]:top-34" />
          <BookMark
            strokeWidth={0.7}
            className="text-primary/15 absolute -right-11.5 -bottom-13 size-70 -rotate-10 xl:-right-15 xl:-bottom-17.5 xl:size-90"
          />
        </div>
        <Logo />
        {/* From 1024 px the sentence and the demo card stand together at the bottom of the half,
            below the shapes in its top corner, or in its middle on a screen at least 896 px high.
            The sentence is smaller in a narrow or short window, so that the page fits without
            scrolling. */}
        <p className="hidden max-w-[36rem] font-serif text-3xl leading-tight -tracking-[0.01em] sm:block lg:mt-auto lg:text-[2rem] lg:leading-[1.25] xl:text-[2.5rem] xl:[@media(max-height:50rem)]:text-[2.125rem]">
          Upload a book, read its summary in five minutes, and ask it questions. Every answer points
          to the passage it came from.
        </p>
        <DemoBooksCard
          onSurface
          className="hidden max-w-[30rem] lg:flex lg:[@media(min-height:56rem)]:mb-auto"
        />
      </div>
      <main className="flex justify-center px-5 pt-7 pb-10 sm:px-8 sm:py-10 lg:flex-1 lg:px-14 lg:py-13 lg:[@media(max-height:46rem)]:py-9">
        <div className="w-full max-w-[27.5rem]">
          {children}
          {/* Not on a phone, where the form comes first; from 1024 px it is in the other half. */}
          <DemoBooksCard className="mt-10 hidden sm:flex lg:hidden" />
        </div>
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
