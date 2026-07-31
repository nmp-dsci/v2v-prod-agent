import { useMemo } from "react";
import type { ActionTier, ToolSpec } from "@/lib/api";
import { useTools } from "@/lib/api";
import { TIER_BLURB, TIER_ORDER, TIER_VARIANT } from "@/lib/semantics";
import { formatAud } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { Flag } from "@/ui/Flag";
import { PageHeader } from "@/ui/PageHeader";
import { Table, TableWrap, Td, Th, Tr } from "@/ui/Table";
import { Empty, ErrorState, Loading } from "@/ui/States";

function tierRank(tier: ActionTier): number {
  const i = TIER_ORDER.indexOf(tier);
  return i === -1 ? TIER_ORDER.length : i;
}

export function ActionMatrixPage() {
  const tools = useTools();

  const sorted = useMemo<ToolSpec[]>(() => {
    return [...(tools.data ?? [])].sort(
      (a, b) => tierRank(a.tier) - tierRank(b.tier) || a.name.localeCompare(b.name),
    );
  }, [tools.data]);

  const presentTiers = TIER_ORDER.filter((t) =>
    sorted.some((s) => s.tier === t),
  );

  return (
    <>
      <PageHeader
        title="Permissible-action matrix"
        description="This table is the policy the guardrail gate enforces — not a description of it. Every tool the model requests is looked up here before it runs, and the gate independently checks the caller's authentication state against the tool's requirements: verified identity for anything that writes, step-up auth plus an explicit read-back confirmation for anything that moves money, and a hard value limit above which the call is escalated to a human rather than executed. The model may request any action; it never decides whether the action is allowed."
      />

      {tools.isPending ? (
        <Loading />
      ) : tools.isError ? (
        <ErrorState error={tools.error} />
      ) : sorted.length === 0 ? (
        <Card>
          <Empty title="No tools declared" />
        </Card>
      ) : (
        <div className="space-y-4">
          <Card>
            <CardHeader
              title="Tools"
              subtitle={`${sorted.length} declared, ordered by risk tier`}
            />
            <TableWrap>
              <Table>
                <thead>
                  <tr>
                    <Th>Tool</Th>
                    <Th>Tier</Th>
                    <Th className="min-w-[280px]">Description</Th>
                    <Th className="text-center">Identity</Th>
                    <Th className="text-center">Step-up</Th>
                    <Th className="text-center">Confirm</Th>
                    <Th className="text-right">Auto limit</Th>
                  </tr>
                </thead>
                <tbody>
                  {sorted.map((t) => (
                    <Tr key={t.name}>
                      <Td className="font-mono text-[13px] whitespace-nowrap text-text">
                        {t.name}
                      </Td>
                      <Td>
                        <Badge variant={TIER_VARIANT[t.tier]}>{t.tier}</Badge>
                      </Td>
                      <Td className="max-w-[420px] text-muted">
                        {t.description}
                      </Td>
                      <Td className="text-center">
                        <Flag on={t.requires_identity} label="Verified identity" />
                      </Td>
                      <Td className="text-center">
                        <Flag on={t.requires_step_up} label="Step-up auth" />
                      </Td>
                      <Td className="text-center">
                        <Flag
                          on={t.requires_confirmation}
                          label="Explicit confirmation"
                        />
                      </Td>
                      <Td className="text-right font-mono tabular-nums whitespace-nowrap">
                        {t.auto_limit_aud === null ? (
                          <span className="text-faint">—</span>
                        ) : (
                          <span className="text-warn">
                            {formatAud(t.auto_limit_aud)}
                          </span>
                        )}
                      </Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
            </TableWrap>
          </Card>

          <Card>
            <CardHeader
              title="Risk tiers"
              subtitle="What each tier means to the gate"
            />
            <CardBody className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {presentTiers.map((tier) => (
                <div
                  key={tier}
                  className="rounded-md border border-border bg-panel-2 p-3"
                >
                  <Badge variant={TIER_VARIANT[tier]}>{tier}</Badge>
                  <p className="mt-2 text-[13px] leading-relaxed text-muted">
                    {TIER_BLURB[tier]}
                  </p>
                </div>
              ))}
            </CardBody>
          </Card>
        </div>
      )}
    </>
  );
}
