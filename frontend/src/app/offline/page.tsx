import Link from "next/link";

export default function OfflinePage() {
  return (
    <main className="auth-stage">
      <section className="surface-card auth-card">
        <div className="brand-mark-badge">Twiggy Offline</div>
        <h1>You are currently offline</h1>
        <p className="muted-copy">
          Check your connection to refresh menus, place orders, and resume live delivery tracking.
        </p>
        <Link href="/restaurants" className="btn-primary">
          Try again
        </Link>
      </section>
    </main>
  );
}
