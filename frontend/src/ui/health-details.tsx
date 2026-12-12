import type { ComponentHealth } from "../services/client.tsx";

const COMPONENT_LABELS: Record<string, string> = {
  data_directory: "Application data folder",
};

interface HealthDetailsProps {
  components: ComponentHealth[];
}

function describe(component: ComponentHealth): string {
  switch (component.detail) {
    case "not writable":
      return "Novellire cannot write to this folder. Check the folder permissions.";
    case "not created yet":
      return "Ready. Novellire will create this folder when you first save something.";
    case "not configured":
      return "No location is configured.";
    default:
      return component.state === "ok" ? "Working normally." : "Needs attention.";
  }
}

export function HealthDetails({ components }: HealthDetailsProps) {
  if (components.length === 0) {
    return <p className="muted">No internal checks were reported.</p>;
  }

  return (
    <dl className="checks">
      {components.map((component) => (
        <div className={`checks__row checks__row--${component.state}`} key={component.name}>
          <dt>{COMPONENT_LABELS[component.name] ?? component.name}</dt>
          <dd>
            <span
              className={`checks__marker checks__marker--${component.state}`}
              aria-hidden="true"
            >
              {component.state === "ok" ? "✓" : "!"}
            </span>
            <span className="checks__state">{component.state === "ok" ? "OK" : "Warning"}</span>
            <span className="checks__detail">{describe(component)}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}
