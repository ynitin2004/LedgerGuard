import { ConsoleShell } from "@/components/console-shell";

export default function RulesLayout({ children }: LayoutProps<"/rules">) {
  return <ConsoleShell>{children}</ConsoleShell>;
}
