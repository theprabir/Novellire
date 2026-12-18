import type { ReactNode } from "react";

interface PanelProps {
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
}

export function Panel({ title, description, children, className }: PanelProps) {
  return (
    <section className={`panel${className ? ` ${className}` : ""}`}>
      <header className="panel__header">
        <h2 className="panel__title">{title}</h2>
        {description ? <p className="panel__description">{description}</p> : null}
      </header>
      <div className="panel__body">{children}</div>
    </section>
  );
}

interface CollapsiblePanelProps {
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
  open: boolean;
  onToggle: () => void;
}

/** A panel whose heading opens and closes its content. */
export function CollapsiblePanel({
  title,
  description,
  children,
  className,
  open,
  onToggle,
}: CollapsiblePanelProps) {
  return (
    <section className={`panel panel--collapsible${open ? " panel--open" : ""}${className ? ` ${className}` : ""}`}>
      <header className="panel__header panel__header--toggle">
        <button
          type="button"
          className="panel__toggle"
          aria-expanded={open}
          onClick={onToggle}
        >
          <span className="panel__chevron" aria-hidden="true">
            {open ? "▾" : "▸"}
          </span>
          <h2 className="panel__title">{title}</h2>
        </button>
        {description ? <p className="panel__description">{description}</p> : null}
      </header>
      {open ? <div className="panel__body">{children}</div> : null}
    </section>
  );
}
