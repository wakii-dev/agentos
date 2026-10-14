import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { fadeInUp, stagger } from '@/lib/motion';

/** MyInstalls — tenant's installed agents. */
export default function MyInstalls() {
  const intl = useIntl();

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <PageHeader title={intl.formatMessage({ id: 'marketplace.installs.title' })} />
      </motion.div>

      <motion.div variants={fadeInUp}>
        <EmptyState
          icon={<EmptyIllustration variant="grid" />}
          title={intl.formatMessage({ id: 'marketplace.installs.empty' })}
          action={
            <Button asChild variant="outline">
              <Link to="/marketplace">
                {intl.formatMessage({ id: 'marketplace.installs.browse_cta' })}
              </Link>
            </Button>
          }
        />
      </motion.div>
    </motion.div>
  );
}
