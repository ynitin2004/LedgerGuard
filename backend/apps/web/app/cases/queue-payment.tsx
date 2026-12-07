import { formatMoney } from "@/lib/format";
import type { PaymentBrief } from "@/lib/types";
import { cn } from "@/lib/utils";

const Dash = () => <span className="text-muted-foreground">—</span>;

/** Queue cells: the list endpoint returns each case's payment brief (amount in minor units). */
export function PaymentAmount({ payment, className }: { payment: PaymentBrief | null; className?: string }) {
  if (!payment) return <Dash />;
  return <span className={cn(className)}>{formatMoney(payment.amount_minor, payment.currency)}</span>;
}

export function PaymentMerchant({
  payment,
  withCategory = false,
  className,
}: {
  payment: PaymentBrief | null;
  withCategory?: boolean;
  className?: string;
}) {
  if (!payment?.merchant) return <Dash />;
  return (
    <span translate="no" className={cn("font-mono text-[0.8125rem]", className)}>
      {payment.merchant}
      {withCategory && payment.mcc ? <span className="ml-2 text-muted-foreground">{payment.mcc}</span> : null}
    </span>
  );
}
