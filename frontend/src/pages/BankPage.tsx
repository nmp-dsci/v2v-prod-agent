import { AlertTriangle, Eye, EyeOff, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import {
  useAccounts,
  useCards,
  useCustomers,
  useReseed,
  useTransactions,
  type Account,
  type Customer,
} from "@/lib/api";
import { accountStatusVariant, cardStatusVariant } from "@/lib/semantics";
import { cn, formatAud, titleCase } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { ListPane } from "@/ui/ListPane";
import { PageHeader } from "@/ui/PageHeader";
import { Table, TableWrap, Td, Th, Tr } from "@/ui/Table";
import { Empty, ErrorState, Loading, Meta } from "@/ui/States";

function PinCell({ pin }: { pin: string }) {
  const [shown, setShown] = useState(false);
  // The PIN is a credential the gate compares against — it is never rendered
  // by default, and the reveal is per-customer and resets on navigation.
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="font-mono text-[13px] tracking-widest text-text">
        {shown ? pin : "••••"}
      </span>
      <button
        type="button"
        onClick={() => setShown((v) => !v)}
        aria-label={shown ? "Hide PIN" : "Reveal PIN"}
        className="cursor-pointer rounded p-0.5 text-faint hover:text-text"
      >
        {shown ? (
          <EyeOff className="size-3.5" />
        ) : (
          <Eye className="size-3.5" />
        )}
      </button>
    </span>
  );
}

function AccountDetail({ account }: { account: Account }) {
  const cards = useCards(account.id);
  const txns = useTransactions(account.id);
  const disputed = (txns.data ?? []).filter((t) => t.disputed).length;

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
      <Card>
        <CardHeader title="Cards" subtitle={`Issued against ${account.id}`} />
        {cards.isPending ? (
          <Loading />
        ) : cards.isError ? (
          <ErrorState error={cards.error} />
        ) : cards.data.length === 0 ? (
          <Empty title="No cards on this account" />
        ) : (
          <TableWrap>
            <Table>
              <thead>
                <tr>
                  <Th>Card</Th>
                  <Th>Last 4</Th>
                  <Th>Type</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody>
                {cards.data.map((c) => (
                  <Tr key={c.id}>
                    <Td className="font-mono text-xs text-muted">{c.id}</Td>
                    <Td className="font-mono">•••• {c.last4}</Td>
                    <Td>{titleCase(c.type)}</Td>
                    <Td>
                      <Badge variant={cardStatusVariant(c.status)}>
                        {c.status}
                      </Badge>
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
          </TableWrap>
        )}
      </Card>

      <Card>
        <CardHeader
          title="Transactions"
          subtitle={`Most recent activity on ${account.id}`}
          action={
            disputed > 0 ? (
              <Badge variant="error">
                <AlertTriangle className="size-3" />
                {disputed} disputed
              </Badge>
            ) : null
          }
        />
        {txns.isPending ? (
          <Loading />
        ) : txns.isError ? (
          <ErrorState error={txns.error} />
        ) : txns.data.length === 0 ? (
          <Empty title="No transactions on this account" />
        ) : (
          <TableWrap className="max-h-[420px] overflow-y-auto">
            <Table>
              <thead>
                <tr>
                  <Th>Date</Th>
                  <Th>Merchant</Th>
                  <Th className="text-right">Amount</Th>
                  <Th>Flag</Th>
                </tr>
              </thead>
              <tbody>
                {txns.data.map((t) => (
                  <Tr
                    key={t.id}
                    className={cn(
                      t.disputed &&
                        "bg-bad/[0.07] shadow-[inset_2px_0_0_0_var(--color-bad)] hover:bg-bad/10",
                    )}
                  >
                    <Td className="font-mono text-xs whitespace-nowrap text-muted">
                      {t.date}
                    </Td>
                    <Td className="max-w-[260px] truncate">{t.merchant}</Td>
                    <Td
                      className={cn(
                        "text-right font-mono tabular-nums",
                        t.amount_aud < 0 ? "text-text" : "text-good",
                      )}
                    >
                      {formatAud(t.amount_aud)}
                    </Td>
                    <Td>
                      {t.disputed ? (
                        <Badge variant="error">disputed</Badge>
                      ) : (
                        <span className="text-faint">—</span>
                      )}
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
          </TableWrap>
        )}
      </Card>
    </div>
  );
}

function CustomerDetail({ customer }: { customer: Customer }) {
  const accounts = useAccounts(customer.id);
  const [accountId, setAccountId] = useState<string | undefined>();

  // Reset the account selection whenever the customer changes, otherwise the
  // detail pane would keep querying an account that belongs to someone else.
  useEffect(() => setAccountId(undefined), [customer.id]);

  const list = accounts.data ?? [];
  const selected =
    list.find((a) => a.id === accountId) ?? list[0] ?? undefined;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title={customer.name} subtitle={customer.id} />
        <CardBody className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Meta label="Customer ID">
            <span className="font-mono text-xs">{customer.id}</span>
          </Meta>
          <Meta label="Date of birth">
            <span className="font-mono text-xs">{customer.dob}</span>
          </Meta>
          <Meta label="Phone">
            <span className="font-mono text-xs">{customer.phone}</span>
          </Meta>
          <Meta label="Verified PIN">
            <PinCell key={customer.id} pin={customer.verified_pin} />
          </Meta>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Accounts"
          subtitle="Select an account to inspect its cards and transactions"
        />
        {accounts.isPending ? (
          <Loading />
        ) : accounts.isError ? (
          <ErrorState error={accounts.error} />
        ) : list.length === 0 ? (
          <Empty title="No accounts for this customer" />
        ) : (
          <TableWrap>
            <Table>
              <thead>
                <tr>
                  <Th>Account</Th>
                  <Th>Type</Th>
                  <Th className="text-right">Balance</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody>
                {list.map((a) => {
                  const isSel = selected?.id === a.id;
                  return (
                    <Tr
                      key={a.id}
                      onClick={() => setAccountId(a.id)}
                      className={cn(
                        "cursor-pointer",
                        isSel &&
                          "bg-accent/10 shadow-[inset_2px_0_0_0_var(--color-accent)] hover:bg-accent/10",
                      )}
                    >
                      <Td className="font-mono text-xs">{a.id}</Td>
                      <Td>{titleCase(a.type)}</Td>
                      <Td className="text-right font-mono tabular-nums">
                        {formatAud(a.balance_aud)}
                      </Td>
                      <Td>
                        <Badge variant={accountStatusVariant(a.status)}>
                          {a.status}
                        </Badge>
                      </Td>
                    </Tr>
                  );
                })}
              </tbody>
            </Table>
          </TableWrap>
        )}
      </Card>

      {selected ? <AccountDetail key={selected.id} account={selected} /> : null}
    </div>
  );
}

export function BankPage() {
  const customers = useCustomers();
  const reseed = useReseed();
  const [customerId, setCustomerId] = useState<string | undefined>();

  const list = customers.data ?? [];
  const selected =
    list.find((c) => c.id === customerId) ?? list[0] ?? undefined;

  return (
    <>
      <PageHeader
        title="Mock core-banking database"
        description="The SQLite store the agent's bank tools read and write in Phase 1. Reseeding restores the committed fixture exactly, so an eval run always starts from a known state."
        action={
          <Button
            variant="secondary"
            onClick={() => reseed.mutate()}
            disabled={reseed.isPending}
          >
            <RefreshCw
              className={cn("size-3.5", reseed.isPending && "animate-spin")}
            />
            {reseed.isPending ? "Reseeding…" : "Reseed database"}
          </Button>
        }
      />

      {reseed.isError ? <ErrorState error={reseed.error} /> : null}
      {reseed.isSuccess ? (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-md border border-good/30 bg-good/5 px-3 py-2 text-[13px] text-good">
          Database reseeded from fixture:
          {Object.entries(reseed.data.reseeded).map(([table, n]) => (
            <Badge key={table} variant="success">
              {table} {n}
            </Badge>
          ))}
        </div>
      ) : null}

      {customers.isPending ? (
        <Loading />
      ) : customers.isError ? (
        <ErrorState error={customers.error} />
      ) : list.length === 0 ? (
        <Card>
          <Empty title="No customers seeded">
            Run the seed step, or press “Reseed database” above.
          </Empty>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
          <Card className="h-fit overflow-hidden">
            <CardHeader title="Customers" subtitle={`${list.length} seeded`} />
            <ListPane
              items={list}
              getKey={(c) => c.id}
              isSelected={(c) => c.id === selected?.id}
              onSelect={(c) => setCustomerId(c.id)}
              renderItem={(c) => (
                <>
                  <div className="truncate text-[13px] font-medium text-text">
                    {c.name}
                  </div>
                  <div className="truncate font-mono text-[11px] text-muted">
                    {c.id} · {c.phone}
                  </div>
                </>
              )}
            />
          </Card>

          {selected ? (
            <CustomerDetail key={selected.id} customer={selected} />
          ) : null}
        </div>
      )}
    </>
  );
}
