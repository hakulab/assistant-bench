import { cn } from 'cn';
import { Check, ChevronDown, CircleCheck } from 'lucide-react';
import { useCallback, useId, useLayoutEffect, useRef, useState, type RefObject } from 'react';

import { Hint } from '@/components/site/Term';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { InlineMarkdown, Markdown, prose } from '@/components/vote/Markdown';
import { band, panel, scroll } from '@/components/vote/panel';
import type { PairView } from '@/lib/arena';
import { formatCountOf } from '@/lib/format';
import { categoryTerms } from '@/lib/glossary';

const checklistHint = {
  term: 'What to check',
  definition: 'Points for you to judge by. The model never saw them.',
};

function StatusBand({
  title,
  votes,
  remaining,
  saved,
  notice,
}: {
  title: string;
  votes: number;
  remaining: number;
  saved: boolean;
  notice: string | null;
}) {
  return (
    <div className="ml-auto flex flex-wrap items-center justify-end gap-x-4 gap-y-2 text-sm text-muted-foreground max-sm:basis-full">
      <span role="status" className="flex items-center gap-1 empty:sr-only max-sm:order-last">
        {saved ? (
          <>
            <Check className="size-4" aria-hidden="true" />
            Saved
          </>
        ) : (
          notice
        )}
      </span>
      <span className="whitespace-nowrap tabular-nums">
        {title},{' '}
        <Hint
          term={{
            term: 'Your votes',
            definition: `${formatCountOf(remaining, 'pair')} left to vote on.`,
          }}
        >
          {formatCountOf(votes, 'vote')}
        </Hint>
      </span>
    </div>
  );
}

export function PromptBrief({
  pair,
  title,
  votes,
  remaining,
  saved,
  notice,
  collapsed,
  onCollapsedChange,
  scrollRef,
}: {
  pair: PairView;
  title: string;
  votes: number;
  remaining: number;
  saved: boolean;
  notice: string | null;
  collapsed: boolean;
  onCollapsedChange: (collapsed: boolean) => void;
  scrollRef: RefObject<HTMLDivElement | null>;
}) {
  const checklistTitle = useId();
  const content = useRef<HTMLDivElement>(null);
  const [moreBelow, setMoreBelow] = useState(false);
  const stacked = pair.render !== 'text';
  const measure = useCallback(() => {
    const element = scrollRef.current;
    if (element !== null) {
      setMoreBelow(element.scrollHeight - element.clientHeight - element.scrollTop > 1);
    }
  }, [scrollRef]);

  useLayoutEffect(() => {
    const element = scrollRef.current;
    const contents = content.current;
    if (element === null || contents === null) {
      return;
    }

    const observer = new ResizeObserver(measure);
    observer.observe(element);
    observer.observe(contents);

    return () => {
      observer.disconnect();
    };
  }, [pair.id, collapsed, measure, scrollRef]);

  return (
    <Collapsible
      open={!collapsed}
      onOpenChange={(open) => {
        onCollapsedChange(!open);
      }}
      asChild
    >
      <Card
        size="sm"
        className={cn(
          panel,
          'data-[state=closed]:self-start md:col-span-2',
          !stacked && 'xl:col-span-1 xl:data-[state=closed]:row-span-1',
        )}
      >
        <div className={cn(band, 'group-data-[state=open]/card:border-b')}>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" size="sm" className="-ml-2">
              <ChevronDown
                className="transition-transform in-data-[state=closed]:-rotate-90"
                aria-hidden="true"
              />
              Prompt
            </Button>
          </CollapsibleTrigger>
          <StatusBand
            title={title}
            votes={votes}
            remaining={remaining}
            saved={saved}
            notice={notice}
          />
        </div>
        <CollapsibleContent asChild>
          <div
            className={cn(
              'relative flex min-h-0 flex-1 flex-col',
              stacked ? 'md:max-h-[25dvh]' : 'md:max-xl:max-h-[25dvh]',
            )}
          >
            <CardContent
              ref={scrollRef}
              role="region"
              aria-label="Prompt contents"
              tabIndex={0}
              onScroll={measure}
              className={cn(scroll, 'text-base')}
            >
              <div ref={content} className="flex flex-col gap-3">
                <Hint term={categoryTerms[pair.category]} side="bottom" />
                <Markdown text={pair.instruction} />
                {pair.checklist.length > 0 && (
                  <section
                    aria-labelledby={checklistTitle}
                    className="flex flex-col gap-1 rounded-lg bg-muted p-3 ring-1 ring-foreground/10"
                  >
                    <h2 id={checklistTitle} className="text-sm font-medium text-muted-foreground">
                      <Hint term={checklistHint} />
                    </h2>
                    <ul className={cn(prose, 'text-muted-foreground')}>
                      {pair.checklist.map((item) => (
                        <li key={item} className="flex gap-2 ps-0">
                          <CircleCheck className="h-lh w-4 shrink-0" aria-hidden="true" />
                          <InlineMarkdown text={item} />
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </div>
            </CardContent>
            {moreBelow && (
              <div
                aria-hidden="true"
                className="pointer-events-none absolute inset-x-0 bottom-0 flex justify-center bg-gradient-to-t from-card from-50% to-transparent pt-6 pb-2 text-xs text-muted-foreground"
              >
                Scroll for more
              </div>
            )}
          </div>
        </CollapsibleContent>
      </Card>
    </Collapsible>
  );
}
