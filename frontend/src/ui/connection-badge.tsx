import type { ConnectionStatus } from "../hooks/use-connection.tsx";

const LABELS: Record<ConnectionStatus, string> = {
  connecting: "Checking connection…",
  online: "Connected",
  degraded: "Connected with warnings",
  offline: "Not connected",
};

const HINTS: Record<ConnectionStatus, string> = {
  connecting: "Contacting the Novellire service running in your terminal.",
  online: "Novellire is running on this computer.",
  degraded:
    "Novellire is running, but one of its internal checks reported a problem. Details are shown below.",
  offline:
    "Novellire cannot reach its local service. Start it again from your novel folder with the novellire command.",
};

interface ConnectionBadgeProps {
  status: ConnectionStatus;
}

export function ConnectionBadge({ status }: ConnectionBadgeProps) {
  return (
    <span className={`badge badge--${status}`} role="status" aria-live="polite" title={HINTS[status]}>
      <span className="badge__dot" aria-hidden="true" />
      {LABELS[status]}
    </span>
  );
}
