/**
 * Honest placeholder for a workspace section that is not built yet.
 *
 * Novellire must never present missing functionality as available, so every
 * not-yet-implemented area of the interface says so explicitly and explains
 * which development phase delivers it.
 */

interface WorkspacePlaceholderProps {
  title: string;
  phase: string;
  summary: string;
}

export function WorkspacePlaceholder({ title, phase, summary }: WorkspacePlaceholderProps) {
  return (
    <div className="placeholder" role="note">
      <p className="placeholder__label">Under development</p>
      <h1 className="placeholder__title">{title}</h1>
      <p className="placeholder__summary">{summary}</p>
      <p className="placeholder__phase">Planned for {phase}.</p>
    </div>
  );
}
