import { cn } from 'cn';
import type { ReactNode } from 'react';

import { bleed } from '@/components/site/PageParts';
import { Button } from '@/components/ui/button';
import { Kbd } from '@/components/ui/kbd';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { ErrorAlert } from '@/components/vote/RecoveryControl';
import type { Choice } from '@/lib/arena';

export const CHOICES: { value: Choice; label: string; key: string; className?: string }[] = [
  { value: 'a', label: 'A is better', key: 'a' },
  { value: 'tie', label: 'Tie', key: 't', className: 'max-sm:order-1' },
  { value: 'both_bad', label: 'Both bad', key: 'x', className: 'max-sm:order-1' },
  { value: 'b', label: 'B is better', key: 'b' },
];

export function Ballot({
  choice,
  undoable,
  locked,
  error,
  recovery,
  onChoose,
  onUndo,
  onSkip,
  onSubmit,
}: {
  choice: Choice | null;
  undoable: boolean;
  locked: boolean;
  error: string | null;
  recovery: ReactNode;
  onChoose: (choice: Choice | null) => void;
  onUndo: () => void;
  onSkip: () => void;
  onSubmit: () => void;
}) {
  return (
    <div
      className={cn(
        bleed,
        'grid gap-2 max-md:sticky max-md:bottom-0 max-md:border-t max-md:bg-background max-md:py-3 sm:grid-cols-[1fr_auto]',
      )}
    >
      {(error !== null || recovery !== null) && (
        <div className="flex flex-col items-start gap-2 sm:col-span-2">
          <ErrorAlert error={error} />
          {recovery}
        </div>
      )}
      <ToggleGroup
        type="single"
        variant="choice"
        size="lg"
        spacing={2}
        value={choice ?? ''}
        disabled={locked}
        onValueChange={(value) => {
          onChoose(CHOICES.find((item) => item.value === value)?.value ?? null);
        }}
        aria-label="Verdict"
        className="grid w-full grid-cols-2 sm:grid-cols-4"
      >
        {CHOICES.map(({ value, label, key, className }) => (
          <ToggleGroupItem
            key={value}
            value={value}
            aria-keyshortcuts={key.toUpperCase()}
            className={className}
          >
            {label}
            <Kbd
              aria-hidden="true"
              className="in-data-[state=on]:bg-primary-foreground in-data-[state=on]:text-primary"
            >
              {key.toUpperCase()}
            </Kbd>
          </ToggleGroupItem>
        ))}
      </ToggleGroup>

      <div className="flex gap-2">
        <Button
          variant="outline"
          size="lg"
          onClick={onUndo}
          disabled={!undoable || locked}
          aria-keyshortcuts="U"
        >
          Undo
          <Kbd aria-hidden="true">U</Kbd>
        </Button>
        <Button
          variant="outline"
          size="lg"
          onClick={onSkip}
          disabled={locked}
          aria-keyshortcuts="S"
        >
          Skip
          <Kbd aria-hidden="true">S</Kbd>
        </Button>
        <Button
          size="lg"
          onClick={onSubmit}
          disabled={choice === null || locked}
          aria-keyshortcuts="Enter"
          className="max-sm:flex-1"
        >
          Submit vote
          <Kbd aria-hidden="true" className="bg-primary-foreground text-primary">
            ↵
          </Kbd>
        </Button>
      </div>
    </div>
  );
}
