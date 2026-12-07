import { ConsoleShell } from "@/components/console-shell";

export default function CasesLayout({ children }: LayoutProps<"/cases">) {
  return <ConsoleShell>{children}</ConsoleShell>;
}
