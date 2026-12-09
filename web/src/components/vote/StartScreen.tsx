import { cn } from 'cn';
import { useId, type ReactNode } from 'react';

import { AspectTitle } from '@/components/site/Method';
import { pageTitle, sectionTitle, wideContainer } from '@/components/site/PageParts';
import { Button } from '@/components/ui/button';
import { ErrorAlert } from '@/components/vote/RecoveryControl';
import type { FamilyView } from '@/lib/arena';
import { groupByAspect, isAspect } from '@/lib/aspects';

export function Screen({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className={cn(wideContainer, 'flex flex-col gap-4 pt-8 pb-16')}>
      <h1 className={pageTitle}>{title}</h1>
      {children}
    </div>
  );
}

export function StartScreen({
  families,
  error,
  recovery,
  onStart,
}: {
  families: FamilyView[] | null;
  error: string | null;
  recovery: ReactNode;
  onStart: (family: string) => void;
}) {
  const groupsId = useId();

  return (
    <Screen title="Choose a family to vote on">
      <ErrorAlert error={error} />
      {recovery && <div className="flex flex-col items-start gap-2">{recovery}</div>}
      {families?.length === 0 && (
        <p className="text-muted-foreground">
          No voting families are available right now. Please check back later.
        </p>
      )}
      {families &&
        groupByAspect(families).map(({ aspect, members }, index) => {
          const id = `${groupsId}-${index}`;

          return (
            <section
              key={JSON.stringify(aspect)}
              className="flex flex-col gap-3"
              aria-labelledby={id}
            >
              <h2 id={id} className={cn(sectionTitle, 'flex items-center gap-2')}>
                {aspect !== null && isAspect(aspect) ? (
                  <AspectTitle aspect={aspect} />
                ) : (
                  (aspect ?? 'Unlisted')
                )}
              </h2>
              <ul className="flex flex-wrap gap-2">
                {members.map((family) => (
                  <li key={family.family}>
                    <Button
                      variant="outline"
                      onClick={() => {
                        onStart(family.family);
                      }}
                    >
                      {family.display_name}
                    </Button>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
    </Screen>
  );
}
