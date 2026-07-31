import { useState } from "react";
import { useKb } from "@/lib/api";
import { Badge } from "@/ui/Badge";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { ListPane } from "@/ui/ListPane";
import { PageHeader } from "@/ui/PageHeader";
import { Prose } from "@/ui/Prose";
import { Empty, ErrorState, Loading } from "@/ui/States";

export function KbPage() {
  const kb = useKb();
  const [docId, setDocId] = useState<string | undefined>();

  const list = kb.data ?? [];
  const selected = list.find((d) => d.id === docId) ?? list[0] ?? undefined;

  return (
    <>
      <PageHeader
        title="Knowledge base"
        description="Synthesized bank product, fee and policy documents. In Phase 2 these are chunked, embedded and exposed to the agent as a search_kb tool — every factual answer the agent gives must be grounded in one of these documents."
      />

      {kb.isPending ? (
        <Loading />
      ) : kb.isError ? (
        <ErrorState error={kb.error} />
      ) : list.length === 0 ? (
        <Card>
          <Empty title="No knowledge-base documents" />
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
          <Card className="h-fit overflow-hidden">
            <CardHeader title="Documents" subtitle={`${list.length} docs`} />
            <ListPane
              items={list}
              getKey={(d) => d.id}
              isSelected={(d) => d.id === selected?.id}
              onSelect={(d) => setDocId(d.id)}
              renderItem={(d) => (
                <>
                  <div className="truncate text-[13px] font-medium text-text">
                    {d.title}
                  </div>
                  <div className="truncate font-mono text-[11px] text-faint">
                    {d.id}
                  </div>
                </>
              )}
            />
          </Card>

          {selected ? (
            <Card>
              <CardHeader
                title={selected.title}
                subtitle={selected.id}
                action={
                  <div className="flex flex-wrap justify-end gap-1">
                    {selected.intents.map((intent) => (
                      <Badge key={intent} variant="info">
                        {intent}
                      </Badge>
                    ))}
                  </div>
                }
              />
              <CardBody>
                <Prose body={selected.body} />
              </CardBody>
            </Card>
          ) : null}
        </div>
      )}
    </>
  );
}
