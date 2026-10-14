/**
 * DomainPacks admin page — self-service registration UI.
 * Pack list, lifecycle state, submit, review queue, sandbox-test launcher.
 */
import { useState } from "react";
import { useIntl } from "react-intl";
import { motion } from "framer-motion";
import { Package } from "lucide-react";

import { PageHeader } from "@/components/composite/PageHeader";
import { EmptyState } from "@/components/composite/EmptyState";
import { StatusBadge } from "@/components/foundation";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
} from "@/components/ui/table";
import { fadeInUp, stagger } from "@/lib/motion";

type PackState = "draft" | "testing" | "review" | "published";

interface PackItem {
  id: string;
  name: string;
  vertical: string;
  version: string;
  state: PackState;
  submittedBy: string;
}

const STATE_MAP: Record<PackState, { status: "ok" | "warn" | "info" | "neutral"; labelKey: string }> = {
  draft: { status: "neutral", labelKey: "admin.domain_packs.state.draft" },
  testing: { status: "warn", labelKey: "admin.domain_packs.state.testing" },
  review: { status: "info", labelKey: "admin.domain_packs.state.review" },
  published: { status: "ok", labelKey: "admin.domain_packs.state.published" },
};

export default function DomainPacks() {
  const intl = useIntl();
  const [packs] = useState<PackItem[]>([]);
  const [reviewQueue] = useState<PackItem[]>([]);

  return (
    <motion.div className="space-y-6" initial="hidden" animate="visible" variants={stagger()}>
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: "admin.domain_packs.title" })}
          subtitle={intl.formatMessage({ id: "admin.domain_packs.subtitle" })}
        />
      </motion.div>

      {/* Registered Packs */}
      <motion.section aria-label={intl.formatMessage({ id: "admin.domain_packs.registered" })} variants={fadeInUp}>
        <h2 className="text-[20px] font-semibold text-ink mb-3">
          {intl.formatMessage({ id: "admin.domain_packs.registered" })}
        </h2>
        {packs.length === 0 ? (
          <EmptyState
            icon={<Package className="h-10 w-10" />}
            title={intl.formatMessage({ id: "admin.domain_packs.empty" })}
          />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-line-soft" style={{ boxShadow: 'var(--depth-1)' }}>
            <Table aria-label={intl.formatMessage({ id: "admin.domain_packs.table_aria" })}>
              <TableHeader>
                <TableRow>
                  <TableHead>{intl.formatMessage({ id: "admin.domain_packs.col.name" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "admin.domain_packs.col.vertical" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "admin.domain_packs.col.version" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "admin.domain_packs.col.state" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "admin.domain_packs.col.actions" })}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {packs.map((p) => {
                  const meta = STATE_MAP[p.state];
                  return (
                    <TableRow key={p.id}>
                      <TableCell className="font-medium">{p.name}</TableCell>
                      <TableCell>{p.vertical}</TableCell>
                      <TableCell className="font-mono text-xs">{p.version}</TableCell>
                      <TableCell>
                        <StatusBadge status={meta.status} label={intl.formatMessage({ id: meta.labelKey })} />
                      </TableCell>
                      <TableCell>
                        <div className="flex gap-2">
                          <Button size="sm" variant="outline" aria-label={`${intl.formatMessage({ id: "admin.domain_packs.action.sandbox" })} ${p.name}`}>
                            {intl.formatMessage({ id: "admin.domain_packs.action.sandbox" })}
                          </Button>
                          <Button size="sm" aria-label={`${intl.formatMessage({ id: "admin.domain_packs.action.submit" })} ${p.name}`}>
                            {intl.formatMessage({ id: "admin.domain_packs.action.submit" })}
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </motion.section>

      {/* Review Queue */}
      <motion.section aria-label={intl.formatMessage({ id: "admin.domain_packs.review_queue" })} variants={fadeInUp}>
        <h2 className="text-[20px] font-semibold text-ink mb-3">
          {intl.formatMessage({ id: "admin.domain_packs.review_queue" })}
        </h2>
        {reviewQueue.length === 0 ? (
          <EmptyState
            icon={<Package className="h-10 w-10" />}
            title={intl.formatMessage({ id: "admin.domain_packs.review_queue_empty" })}
          />
        ) : (
          <div className="space-y-3">
            {reviewQueue.map((p) => (
              <div
                key={p.id}
                className="rounded-lg border border-line-soft bg-paper p-4"
                style={{ boxShadow: 'var(--depth-1)' }}
              >
                <div className="flex items-center justify-between gap-4">
                  <div>
                    <h3 className="font-semibold text-sm">{p.name} v{p.version}</h3>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      {intl.formatMessage({ id: "admin.domain_packs.submitted_by" })}: {p.submittedBy}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" aria-label={`${intl.formatMessage({ id: "admin.domain_packs.action.approve" })} ${p.name}`}>
                      {intl.formatMessage({ id: "admin.domain_packs.action.approve" })}
                    </Button>
                    <Button size="sm" variant="destructive" aria-label={`${intl.formatMessage({ id: "admin.domain_packs.action.reject" })} ${p.name}`}>
                      {intl.formatMessage({ id: "admin.domain_packs.action.reject" })}
                    </Button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </motion.section>
    </motion.div>
  );
}
