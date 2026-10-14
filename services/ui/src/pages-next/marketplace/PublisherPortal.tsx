import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { fadeInUp, stagger } from '@/lib/motion';

/** PublisherPortal — publisher dashboard: listings, publish form. */
export default function PublisherPortal() {
  const intl = useIntl();

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'marketplace.publisher.title' })}
          action={
            <Button>
              <Plus size={16} strokeWidth={1.5} className="mr-1" aria-hidden />
              {intl.formatMessage({ id: 'marketplace.publisher.publish_cta' })}
            </Button>
          }
        />
      </motion.div>

      <motion.section variants={fadeInUp} aria-label={intl.formatMessage({ id: 'marketplace.publisher.listings_aria' })}>
        <h2 className="text-xl font-semibold text-ink mb-3">{intl.formatMessage({ id: 'marketplace.publisher.my_listings' })}</h2>
        <EmptyState
          icon={<EmptyIllustration variant="list" />}
          title={intl.formatMessage({ id: 'marketplace.publisher.empty' })}
          description={intl.formatMessage({ id: 'marketplace.publisher.empty_description' })}
        />
      </motion.section>
    </motion.div>
  );
}
