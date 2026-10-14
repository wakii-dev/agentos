import { useState } from 'react';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Search } from 'lucide-react';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration, Toolbar } from '@/components/foundation';
import { fadeInUp, stagger } from '@/lib/motion';
import { useDomains } from '@/hooks/useDomains';

/** Title-case a vertical slug for display when there's no curated i18n label
 *  (e.g. a freshly-registered domain). 'finance' → 'Finance', 'cash_recon' →
 *  'Cash Recon'. */
function humanizeVertical(v: string): string {
  return v
    .split(/[_\s-]+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

/** Marketplace — browse, search, filter + featured/top-rated/trending. */
export default function Marketplace() {
  const intl = useIntl();
  const [search, setSearch] = useState('');
  const [vertical, setVertical] = useState('');
  // Verticals come from the DB-backed domain catalog (config-sot P1 — Domain SoT)
  // instead of a hardcoded enum. Known verticals keep their curated i18n labels;
  // any new vertical is title-cased from its slug. 'all' is always offered.
  const { verticals } = useDomains();
  const verticalLabel = (v: string): string => {
    // Use the curated i18n label when one exists; otherwise title-case the slug.
    // Probe intl.messages directly — formatMessage falls back to the id (not the
    // empty defaultMessage) for an unknown key, which we don't want here.
    const id = `marketplace.vertical.${v}`;
    return intl.messages[id] ? intl.formatMessage({ id }) : humanizeVertical(v);
  };

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'marketplace.title' })}
          subtitle={intl.formatMessage({ id: 'marketplace.subtitle' })}
        />
      </motion.div>

      {/* Search + Filter */}
      <motion.div variants={fadeInUp}>
        <Toolbar>
          <div className="relative max-w-xs flex-1">
            <Search strokeWidth={1.5} className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
            <Input
              type="search"
              placeholder={intl.formatMessage({ id: 'marketplace.search_placeholder' })}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label={intl.formatMessage({ id: 'marketplace.search_aria' })}
              className="pl-9"
            />
          </div>
          <div>
            <label htmlFor="filter-vertical" className="sr-only">
              {intl.formatMessage({ id: 'marketplace.vertical_label' })}
            </label>
            <Select value={vertical} onValueChange={setVertical}>
              <SelectTrigger id="filter-vertical" className="w-[180px]">
                <SelectValue placeholder={intl.formatMessage({ id: 'marketplace.all_verticals' })} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{intl.formatMessage({ id: 'marketplace.all_verticals' })}</SelectItem>
                {verticals.map((v) => (
                  <SelectItem key={v} value={v}>{verticalLabel(v)}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </Toolbar>
      </motion.div>

      {/* Featured */}
      <motion.section variants={fadeInUp} aria-label={intl.formatMessage({ id: 'marketplace.featured_aria' })}>
        <h2 className="text-xl font-semibold text-ink mb-3">{intl.formatMessage({ id: 'marketplace.featured' })}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-36 w-full rounded-lg" />
          ))}
        </div>
      </motion.section>

      {/* Top Rated */}
      <motion.section variants={fadeInUp} aria-label={intl.formatMessage({ id: 'marketplace.top_rated_aria' })}>
        <h2 className="text-xl font-semibold text-ink mb-3">{intl.formatMessage({ id: 'marketplace.top_rated' })}</h2>
        <EmptyState
          icon={<EmptyIllustration variant="search" />}
          title={intl.formatMessage({ id: 'marketplace.section_empty.title' })}
          description={intl.formatMessage({ id: 'marketplace.section_empty.description' })}
        />
      </motion.section>

      {/* Trending */}
      <motion.section variants={fadeInUp} aria-label={intl.formatMessage({ id: 'marketplace.trending_aria' })}>
        <h2 className="text-xl font-semibold text-ink mb-3">{intl.formatMessage({ id: 'marketplace.trending' })}</h2>
        <EmptyState
          icon={<EmptyIllustration variant="search" />}
          title={intl.formatMessage({ id: 'marketplace.section_empty.title' })}
          description={intl.formatMessage({ id: 'marketplace.section_empty.description' })}
        />
      </motion.section>
    </motion.div>
  );
}
