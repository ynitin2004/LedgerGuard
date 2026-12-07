import { ConsoleShell } from "@/components/console-shell";

export default function OverviewLayout({ children }: LayoutProps<"/overview">) {
  return <ConsoleShell>{children}</ConsoleShell>;
}
