import { AppHeader } from "@/components/app-header";

export default function CasesLayout({ children }: LayoutProps<"/cases">) {
  return (
    <>
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-surface px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <AppHeader />
      <main id="main" className="mx-auto w-full max-w-[90rem] px-4 pt-6 pb-16 sm:px-6">
        {children}
      </main>
    </>
  );
}
