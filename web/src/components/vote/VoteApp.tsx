import { cn } from 'cn';
import { useEffect, useEffectEvent, useLayoutEffect, useRef } from 'react';

import { wideContainer } from '@/components/site/PageParts';
import { Button } from '@/components/ui/button';
import { Toggle } from '@/components/ui/toggle';
import { Ballot, CHOICES } from '@/components/vote/Ballot';
import { DefectPicker } from '@/components/vote/DefectPicker';
import { OutputPane } from '@/components/vote/OutputPane';
import { PromptBrief } from '@/components/vote/PromptBrief';
import { ErrorAlert, RecoveryControl } from '@/components/vote/RecoveryControl';
import { Screen, StartScreen } from '@/components/vote/StartScreen';
import { useVoteSession } from '@/components/vote/use-vote-session';
import type { TaggedDefects } from '@/lib/arena';
import { familyTitle } from '@/lib/aspects';
import type { Defect } from '@/lib/defects';
import { formatCountOf } from '@/lib/format';
import { writeDraft } from '@/lib/vote-flow';

const SIDES: { side: 'A' | 'B'; key: keyof TaggedDefects }[] = [
  { side: 'A', key: 'a' },
  { side: 'B', key: 'b' },
];

const DEFECT_KEYS: Record<keyof TaggedDefects, readonly string[]> = {
  a: ['1', '2', '3', '4', '5'],
  b: ['6', '7', '8', '9', '0'],
};

function keyedDefects(defects: readonly Defect[]) {
  return new Map(
    SIDES.flatMap(({ key }) =>
      DEFECT_KEYS[key].flatMap((shortcut, index) => {
        const defect = defects.at(index);

        return defect === undefined ? [] : [[shortcut, { key, defect }] as const];
      }),
    ),
  );
}

function Notice({ notice }: { notice: string | null }) {
  return (
    notice !== null && (
      <p role="status" className="text-sm text-muted-foreground">
        {notice}
      </p>
    )
  );
}

/**
 * The vote page. The server keeps the pending pair, and this tab keeps the voter's draft and view
 * in `sessionStorage`, so a reload shows exactly what the voter saw and never sends a vote.
 */
export function VoteApp() {
  const {
    family,
    families,
    state,
    pair,
    draft,
    sitekey,
    voteFailed,
    error,
    reloadRequired,
    notice,
    saved,
    nextPairFailure,
    busy,
    locked,
    start,
    reconnect,
    verified,
    update,
    submit,
    skip,
    undo,
    toggleDefect,
  } = useVoteSession();
  const pairView = useRef<HTMLDivElement>(null);
  const prompt = useRef<HTMLDivElement>(null);
  const panes = useRef<Record<keyof TaggedDefects, HTMLDivElement | null>>({ a: null, b: null });

  const title = familyTitle(
    families?.find((item) => item.family === family) ?? {
      aspect: null,
      display_name: family ?? '',
    },
  );

  const placePair = useEffectEvent(() => {
    pairView.current?.focus({ preventScroll: true });
    const offsets = draft?.scroll ?? { window: 0, prompt: 0, a: 0, b: 0 };
    window.scrollTo({ top: offsets.window });
    for (const { key } of SIDES) {
      const pane = panes.current[key];
      if (pane !== null) {
        pane.scrollTop = offsets[key];
      }
    }
  });

  useLayoutEffect(() => {
    placePair();
  }, [pair?.id]);

  const placePrompt = useEffectEvent(() => {
    if (prompt.current !== null) {
      prompt.current.scrollTop = draft?.scroll.prompt ?? 0;
    }
  });

  useLayoutEffect(() => {
    placePrompt();
  }, [pair?.id, draft?.collapsed]);

  const onPageHide = useEffectEvent(() => {
    if (draft !== null) {
      writeDraft({
        ...draft,
        scroll: {
          window: Math.max(0, window.scrollY),
          prompt: Math.max(0, prompt.current?.scrollTop ?? draft.scroll.prompt),
          a: Math.max(0, panes.current.a?.scrollTop ?? 0),
          b: Math.max(0, panes.current.b?.scrollTop ?? 0),
        },
      });
    }
  });

  useEffect(() => {
    const listener = () => {
      onPageHide();
    };
    window.addEventListener('pagehide', listener);

    return () => {
      window.removeEventListener('pagehide', listener);
    };
  }, []);

  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (event.defaultPrevented || event.isComposing || event.repeat || busy) {
      return;
    }

    const target = event.target;
    if (event.metaKey || event.ctrlKey || event.altKey) {
      return;
    }

    if (event.key === 'Enter') {
      if (target instanceof Node && target.contains(pairView.current)) {
        event.preventDefault();
        submit();
      }
      return;
    }

    if (
      !(target instanceof Element) ||
      !pairView.current?.contains(target) ||
      target.closest('input, select, textarea, [contenteditable], [role="textbox"]') !== null
    ) {
      return;
    }

    const key = event.key.toLowerCase();
    if (locked) {
      return;
    }
    if (key === 'u') {
      event.preventDefault();
      undo();
      return;
    }
    if (pair === null) {
      return;
    }
    if (key === 's') {
      event.preventDefault();
      skip();
      return;
    }

    const picked = CHOICES.find((item) => item.key === key);
    const keyed = keyedDefects(pair.defects).get(event.key);
    if (picked) {
      update({ choice: picked.value });
    } else if (keyed !== undefined) {
      toggleDefect(keyed.key, keyed.defect);
    } else {
      return;
    }

    event.preventDefault();
  });

  useEffect(() => {
    window.addEventListener('keydown', onKey);

    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  const recovery = (
    <RecoveryControl
      sitekey={sitekey}
      reloadRequired={reloadRequired}
      voteFailed={voteFailed}
      nextPairFailure={nextPairFailure}
      error={error}
      family={family}
      busy={busy}
      onVerified={verified}
      onSubmit={submit}
      onReconnect={reconnect}
    />
  );

  if (state === null) {
    if (family !== undefined) {
      return (
        <Screen title={nextPairFailure === null ? 'Connecting to voting' : 'Vote saved'}>
          {nextPairFailure === null && sitekey === null && error === null && (
            <p role="status">Checking your browser...</p>
          )}
          <ErrorAlert error={error} />
          <div className="flex flex-col items-start gap-2">{recovery}</div>
        </Screen>
      );
    }

    return (
      <StartScreen
        families={families}
        error={error}
        recovery={reloadRequired ? recovery : null}
        onStart={start}
      />
    );
  }

  if (pair === null || draft === null) {
    return (
      <div
        ref={pairView}
        tabIndex={-1}
        role="group"
        aria-label="Completed family"
        className="outline-none"
      >
        <Screen title="No pairs left">
          <p className="text-muted-foreground">
            {formatCountOf(state.votes, 'vote')} recorded on {title}.
          </p>
          <Notice notice={notice} />
          <ErrorAlert error={error} />
          {recovery}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" className="text-foreground" asChild>
              <a href={window.location.pathname}>Choose another family</a>
            </Button>
            <Button variant="outline" onClick={undo} disabled={state.undo === null || locked}>
              Undo last vote
            </Button>
          </div>
        </Screen>
      </div>
    );
  }

  const hasText = pair.render === 'text';

  return (
    <div
      ref={pairView}
      tabIndex={-1}
      role="group"
      aria-label={`Pair ${state.votes + 1}`}
      className={cn(wideContainer, 'flex flex-col gap-3 py-3 outline-none md:min-h-0 md:flex-1')}
    >
      <h1 className="sr-only">Compare outputs</h1>
      <div
        className={cn(
          'grid gap-3 md:min-h-0 md:flex-1 md:grid-cols-2 md:grid-rows-[auto_minmax(0,1fr)]',
          hasText &&
            'xl:grid-cols-[minmax(0,24rem)_minmax(0,1fr)_minmax(0,1fr)] xl:gap-y-0 xl:*:row-span-2 xl:*:grid xl:*:grid-cols-1 xl:*:grid-rows-subgrid',
        )}
      >
        <PromptBrief
          pair={pair}
          title={title}
          votes={state.votes}
          remaining={state.remaining}
          saved={saved}
          notice={notice}
          scrollRef={prompt}
          collapsed={draft.collapsed}
          onCollapsedChange={(collapsed) => {
            update({
              collapsed,
              scroll: {
                ...draft.scroll,
                prompt: Math.max(0, prompt.current?.scrollTop ?? draft.scroll.prompt),
              },
            });
          }}
        />
        {SIDES.map(({ side, key }) => (
          <OutputPane
            key={`${key}-${pair.id}`}
            side={side}
            {...(pair.render === 'html'
              ? { render: pair.render, previewUrl: `/api/previews/${pair.id}/${key}` }
              : { render: pair.render, text: pair[key] })}
            asMarkdown={draft.markdown}
            scrollRef={(element) => {
              panes.current[key] = element;
            }}
            controls={
              pair.defects.length > 0 && (
                <DefectPicker
                  side={side}
                  defects={pair.defects}
                  tagged={draft.defects[key]}
                  disabled={locked}
                  keys={DEFECT_KEYS[key]}
                  onToggle={(defect) => {
                    toggleDefect(key, defect);
                  }}
                />
              )
            }
          />
        ))}
      </div>

      {hasText && (
        <div className="flex flex-wrap items-center gap-3">
          <Toggle
            variant="outline"
            pressed={draft.markdown}
            onPressedChange={(markdown) => {
              update({ markdown });
            }}
          >
            Render Markdown
          </Toggle>
        </div>
      )}

      <Ballot
        choice={draft.choice}
        undoable={state.undo !== null}
        locked={locked}
        error={error}
        recovery={sitekey !== null || voteFailed || reloadRequired ? recovery : null}
        onChoose={(choice) => {
          update({ choice });
        }}
        onUndo={undo}
        onSkip={skip}
        onSubmit={submit}
      />
    </div>
  );
}
