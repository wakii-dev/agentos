/**
 * OnboardingReviewQueue — Admin queue page for reviewing onboarding sessions.
 *
 * WS 4.5 — Adaptive AI for new domains.
 */
import { useState } from "react";
import { useIntl } from "react-intl";
import { motion } from "framer-motion";
import { Inbox } from "lucide-react";

import { PageHeader } from "@/components/composite/PageHeader";
import { EmptyState } from "@/components/composite/EmptyState";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
} from "@/components/ui/table";
import { fadeInUp, stagger } from "@/lib/motion";

interface ReviewItem {
  session_id: string;
  tenant_id: string;
  state: string;
  created_at: number;
  data: Record<string, unknown>;
}

export function OnboardingReviewQueue() {
  const intl = useIntl();
  const [queue, _setQueue] = useState<ReviewItem[]>([]);
  const [loading, _setLoading] = useState(false);

  return (
    <motion.div className="space-y-6" initial="hidden" animate="visible" variants={stagger()}>
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: "onboarding_review_queue.title" })}
          subtitle={intl.formatMessage({ id: "onboarding_review_queue.subtitle" })}
        />
      </motion.div>

      <motion.div variants={fadeInUp}>
        {loading && (
          <div className="space-y-3">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        )}

        {!loading && queue.length === 0 && (
          <EmptyState
            icon={<Inbox className="h-10 w-10" />}
            title={intl.formatMessage({ id: "onboarding_review_queue.empty" })}
          />
        )}

        {!loading && queue.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-line-soft" style={{ boxShadow: 'var(--depth-1)' }}>
            <Table aria-label={intl.formatMessage({ id: "onboarding_review_queue.table_aria" })}>
              <TableHeader>
                <TableRow>
                  <TableHead>{intl.formatMessage({ id: "onboarding_review_queue.col.session_id" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "onboarding_review_queue.col.tenant" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "onboarding_review_queue.col.state" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "onboarding_review_queue.col.created_at" })}</TableHead>
                  <TableHead>{intl.formatMessage({ id: "onboarding_review_queue.col.action" })}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {queue.map((item) => (
                  <TableRow key={item.session_id}>
                    <TableCell className="font-mono text-xs">{item.session_id}</TableCell>
                    <TableCell>{item.tenant_id}</TableCell>
                    <TableCell>{item.state}</TableCell>
                    <TableCell>{new Date(item.created_at * 1000).toLocaleDateString("vi-VN")}</TableCell>
                    <TableCell>
                      <div className="flex gap-2">
                        <Button size="sm" aria-label={`${intl.formatMessage({ id: "onboarding_review_queue.action.approve" })} ${item.session_id}`}>
                          {intl.formatMessage({ id: "onboarding_review_queue.action.approve" })}
                        </Button>
                        <Button variant="destructive" size="sm" aria-label={`${intl.formatMessage({ id: "onboarding_review_queue.action.reject" })} ${item.session_id}`}>
                          {intl.formatMessage({ id: "onboarding_review_queue.action.reject" })}
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </motion.div>
    </motion.div>
  );
}

export default OnboardingReviewQueue;
