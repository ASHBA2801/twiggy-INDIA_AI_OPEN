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
            Heritage South Indian tiffin, full ingredient clarity, and live tracking.
          </h1>
          <p className="landing-lead">
            Explore Dakshin Heritage Tiffin&apos;s fresh pure-veg menu — from crisp ghee podi
            dosas and high-protein moong pesarattu to degree filter coffee. Inspect every
            ingredient, allergen, and macro before you order, with Genie AI and live support
            built right in.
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
            <img src="/images/dishes/dish-benne-masala-dosa.jpg" alt="" />
            <img src="/images/dishes/dish-filter-coffee.jpg" alt="" />
          </div>
          <div className="preview-item">
            <strong>Complete Ingredient &amp; Allergen Clarity</strong>
            <span>Hold any dish on mobile or click maximize on laptop to check exact ingredients, quantities, allergens, and macros.</span>
          </div>
          <div className="preview-item">
            <strong>Twiggy Genie AI Ordering</strong>
            <span>Ask Genie for high-protein, dairy-free, or spicy picks with human-in-the-loop order confirmation and safety memory.</span>
          </div>
          <div className="preview-item">
            <strong>Live Tracking &amp; AI-First Support</strong>
            <span>Follow your order live from kitchen confirmation to doorstep, and chat with AI-first customer support anytime.</span>
          </div>
        </aside>
      </main>
    </div>
  );
}
