import type { ReactNode } from "react";

/** Scaffolding page shell. Lists planned (NOT yet implemented) capabilities. */
export function PageShell({
  title,
  description,
  planned,
}: {
  title: string;
  description?: string;
  planned?: string[];
}) {
  return (
    <section className="card">
      <h1>{title}</h1>
      <span className="badge">Scaffold – not implemented</span>
      {description && <p>{description}</p>}
      {planned && (
        <>
          <h3>Planned capabilities</h3>
          <ul>
            {planned.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export type { ReactNode };
