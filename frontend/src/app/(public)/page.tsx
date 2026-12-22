import Link from "next/link";

export default function Home() {
  return (
    <div className="landing-shell">
      <header className="landing-header">
        <Link href="/" className="brand-wordmark">
          <img
            src="/icons/icon.svg"
            alt=""
            width={30}
            height={30}
            style={{ borderRadius: 8 }}
          />
          <span>Twiggy</span>
        </Link>
        <div style={{ display: "flex", gap: 10 }}>
          <Link href="/login" className="btn-ghost">
            Sign in
          </Link>
          <Link href="/register" className="btn-primary">
            Create account
          </Link>
        </div>
      </header>

      <main className="landing-hero">
        <section>
          <h1 className="landing-title">
            Nearby kitchens, full ingredient clarity, and live order tracking.
          </h1>
          <p className="landing-lead">
            Sort local restaurants by distance, rating, or price. Hold any dish card on mobile
            or click maximize on laptop to inspect every ingredient, allergen, and macro before
            you order — with Genie right beside you.
          </p>
          <div className="landing-actions">
            <Link href="/register" className="btn-primary" style={{ minHeight: 48, padding: "0 24px" }}>
              Start ordering
            </Link>
            <Link href="/login" className="btn-secondary" style={{ minHeight: 48, padding: "0 24px" }}>
              Sign in to Twiggy
            </Link>
          </div>
        </section>

        <aside className="landing-preview" aria-label="Customer highlights">
          <div className="landing-photo-strip" aria-hidden="true">
            <img src="/images/dishes/dish-ghee-podi-dosa.jpg" alt="" />
            <img src="/images/dishes/dish-hyderabadi-chicken-biryani.jpg" alt="" />
            <img src="/images/dishes/dish-burrata-margherita.jpg" alt="" />
          </div>
          <div className="preview-item">
            <strong>Installable Mobile &amp; Laptop PWA</strong>
            <span>Fast standalone app shell with bottom navigation on mobile and a docked Genie side panel on desktop.</span>
          </div>
          <div className="preview-item">
            <strong>Complete Ingredient Breakdown</strong>
            <span>Every dish lists exact ingredients, quantities, culinary notes, allergens, and nutrition facts.</span>
          </div>
          <div className="preview-item">
            <strong>Live WebSocket + Google Maps Tracking</strong>
            <span>Follow your assigned order route from kitchen confirmation to your doorstep in real time.</span>
          </div>
        </aside>
      </main>
    </div>
  );
}
