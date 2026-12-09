import { Button } from '@/components/ui/button';
import { Verification } from '@/components/vote/Verification';

export function ErrorAlert({ error }: { error: string | null }) {
  return (
    error !== null && (
      <p role="alert" className="text-sm text-destructive">
        {error}
      </p>
    )
  );
}

interface RecoveryControlProps {
  sitekey: string | null;
  reloadRequired: boolean;
  voteFailed: boolean;
  nextPairFailure: 'retry' | 'no_round' | null;
  error: string | null;
  family: string | undefined;
  busy: boolean;
  onVerified: () => void;
  onSubmit: () => void;
  onReconnect: () => void;
}

/** The single recovery action matching the session's current admission, reload, or retry state. */
export function RecoveryControl({
  sitekey,
  reloadRequired,
  voteFailed,
  nextPairFailure,
  error,
  family,
  busy,
  onVerified,
  onSubmit,
  onReconnect,
}: RecoveryControlProps) {
  if (sitekey !== null) {
    return <Verification sitekey={sitekey} onReady={onVerified} />;
  }
  if (reloadRequired) {
    return (
      <Button
        disabled={busy}
        onClick={() => {
          window.location.reload();
        }}
      >
        Reload page
      </Button>
    );
  }
  if (voteFailed) {
    return (
      <Button disabled={busy} onClick={onSubmit}>
        Retry vote
      </Button>
    );
  }
  if (nextPairFailure === 'no_round') {
    return (
      <Button asChild>
        <a href={window.location.pathname}>Choose another family</a>
      </Button>
    );
  }
  if (error !== null && family !== undefined) {
    return (
      <Button disabled={busy} onClick={onReconnect}>
        {nextPairFailure === 'retry' ? 'Retry next pair' : 'Retry connection'}
      </Button>
    );
  }
  return null;
}
