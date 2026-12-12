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
