import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { fadeInUp, stagger } from '@/lib/motion';

/** ListingDetail — detail + reviews + install button. */
export default function ListingDetail() {
  const intl = useIntl();

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'marketplace.detail.title' })}
          action={
            <Button aria-label={intl.formatMessage({ id: 'marketplace.detail.install_btn' })}>
              {intl.formatMessage({ id: 'marketplace.detail.install' })}
            </Button>
          }
        />
      </motion.div>

      {/* Listing Info */}
      <motion.section variants={fadeInUp} aria-label={intl.formatMessage({ id: 'marketplace.detail.info_aria' })}>
        <Skeleton className="h-32 w-full rounded-lg" />
      </motion.section>

      {/* Reviews */}
      <motion.section variants={fadeInUp} aria-label={intl.formatMessage({ id: 'marketplace.detail.reviews_aria' })}>
        <h2 className="text-xl font-semibold text-ink mb-3">{intl.formatMessage({ id: 'marketplace.detail.reviews' })}</h2>
        <EmptyState
          icon={<EmptyIllustration variant="list" />}
          title={intl.formatMessage({ id: 'marketplace.detail.no_reviews' })}
        />
      </motion.section>
    </motion.div>
  );
}
