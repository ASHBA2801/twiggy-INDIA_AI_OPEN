"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowLeftIcon, BagIcon, BarChartIcon, BikeIcon, BoltIcon, CloseIcon, FileTextIcon, HomeIcon,
  LinkIcon, MenuIcon, MessageSquareIcon, NavigationIcon, PrinterIcon, RotateCcwIcon, ShieldCheckIcon, SparkleIcon, StarIcon, UserIcon,
} from "@/components/customer/icons";
import { useAdminAccess } from "@/hooks/use-admin-access";
import { useAuth } from "@/hooks/use-auth";
import type { AdminHealth } from "@/types/admin";
import { AdminAudit } from "./admin-audit";
import { AdminDeliveryPartners } from "./admin-delivery-partners";
import { AdminGeniePanel } from "./admin-genie-panel";
import { AdminGstFiling } from "./admin-gst-filing";
import { AdminMcpConnections } from "./admin-mcp-connections";
import { AdminComplaints, AdminReviews, AdminUsers } from "./admin-operations";
import { AdminOrders } from "./admin-orders";
import { AdminOrderTracking } from "./admin-order-tracking";
import { AdminRestaurants } from "./admin-restaurants";
import { AdminStatistics } from "./admin-statistics";
import { AdminAi } from "./admin-ai";
import { Badge, RequestError, formatCount, useAdminResource } from "./admin-ui";
import styles from "./admin.module.css";

const SECTIONS = [
  { id: "overview", label: "Overview", icon: BoltIcon },
  { id: "statistics", label: "Statistics", icon: BarChartIcon },
  { id: "orders", label: "Orders", icon: BagIcon },
  { id: "order-tracking", label: "Order tracking", icon: NavigationIcon },
  { id: "restaurants", label: "Restaurants", icon: HomeIcon },
  { id: "delivery-partners", label: "Delivery partners", icon: BikeIcon },
  { id: "users", label: "Users", icon: UserIcon },
  { id: "audit", label: "Audit reports", icon: FileTextIcon },
  { id: "gst-filing", label: "GST filing", icon: PrinterIcon },
  { id: "reviews", label: "Reviews", icon: StarIcon },
  { id: "complaints", label: "Complaints", icon: MessageSquareIcon },
  { id: "ai", label: "AI settings", icon: ShieldCheckIcon },
  { id: "mcp", label: "Connect AI (MCP)", icon: LinkIcon },
] as const;

export type AdminSectionId = (typeof SECTIONS)[number]["id"];

const METRICS = [
  { label: "Users", fields: [["Total users", "users_total"], ["Active users", "users_active"], ["Active sessions", "sessions_active"]] },
  { label: "Marketplace", fields: [["Restaurants", "restaurants_total"], ["Delivery partners", "delivery_partners_total"], ["Orders", "orders_total"], ["Reviews", "reviews_total"]] },
  { label: "Complaints", fields: [["Open", "complaints_open"], ["In review", "complaints_in_review"], ["Resolved", "complaints_resolved"]] },
] as const;

function uptimeLabel(seconds: number) {
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (days) return `${days}d ${hours % 24}h`;
  if (hours) return `${hours}h ${minutes % 60}m`;
  return `${minutes}m`;
}

function Overview({ token }: { token: string }) {
  const { data, failed, pending, reload } = useAdminResource<AdminHealth>(token, "/health");

  return (
    <section className={styles.section} aria-labelledby="health-heading">
      <div className={styles.sectionHeading}>
        <div><h2 id="health-heading">System health</h2><p>Service status and activity across Twiggy.</p></div>
        <button type="button" className={styles.secondary} disabled={pending} onClick={reload}>
          <RotateCcwIcon size={15} /> Refresh
        </button>
      </div>
      {failed && <RequestError message="System health could not be loaded." retry={reload} />}
      {pending && !data && <p className={styles.empty} role="status">Checking system health…</p>}
      {data && (
        <>
          <div className={styles.healthGrid} aria-busy={pending}>
            <div className={styles.healthItem}>
              <span>Application</span>
              <Badge tone={data.status === "ok" ? "brand" : "danger"}>
                {data.status === "ok" ? "Operational" : "Degraded"}
              </Badge>
            </div>
            <div className={styles.healthItem}>
              <span>Database</span>
              <Badge tone={data.database === "ok" ? "brand" : "danger"}>
                {data.database === "ok" ? "Connected" : "Unavailable"}
              </Badge>
            </div>
            <div className={styles.healthItem}><span>Uptime</span><strong>{uptimeLabel(data.uptime_seconds)}</strong></div>
          </div>
          {data.database === "unavailable" && <p role="status" className={styles.notice}>Activity counts are unavailable while the database is offline.</p>}
          <div className={styles.statGrid}>
            {METRICS.map((group) => (
              <article className={styles.card} key={group.label}>
                <h3>{group.label}</h3>
                <dl className={styles.metrics}>
                  {group.fields.map(([label, key]) => (
                    <div key={key}><dt>{label}</dt><dd>{formatCount(data[key])}</dd></div>
                  ))}
                </dl>
              </article>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

const PRIMARY_MOBILE_SECTIONS = [
  { id: "overview", label: "Overview", icon: BoltIcon },
  { id: "orders", label: "Orders", icon: BagIcon },
  { id: "restaurants", label: "Kitchens", icon: HomeIcon },
  { id: "delivery-partners", label: "Partners", icon: BikeIcon },
] as const;

const PRIMARY_MOBILE_IDS = new Set<string>(PRIMARY_MOBILE_SECTIONS.map((s) => s.id));

function Dashboard({
  token,
  initialSection = "overview",
  standaloneOrders = false,
}: {
  token: string;
  initialSection?: AdminSectionId;
  standaloneOrders?: boolean;
}) {
  const [section, setSection] = useState<AdminSectionId>(initialSection);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [genieOpen, setGenieOpen] = useState(false);
  const { user } = useAuth();
  const activeSection = SECTIONS.find((s) => s.id === section) ?? SECTIONS[0];
  const moreIsActive = mobileMenuOpen || !PRIMARY_MOBILE_IDS.has(section);

  useEffect(() => {
    setSection(initialSection);
  }, [initialSection]);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setMobileMenuOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileMenuOpen]);

  function selectSection(nextId: AdminSectionId) {
    setSection(nextId);
    setMobileMenuOpen(false);
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  return (
    <div className={`${styles.frame} ${genieOpen ? styles.frameGenieOpen : ""}`}>
      <header className={styles.topbar}>
        <div className={styles.topbarInner}>
          <Link href="/admin" className={styles.brandLink}>
            <span className={styles.brandIcon}><ShieldCheckIcon size={22} /></span>
            <span>Twiggy</span>
            <span className={styles.brandTag}>Admin</span>
          </Link>
          <div className={styles.topbarActions}>
            <button
              type="button"
              className={styles.genieToggle}
              aria-expanded={genieOpen}
              data-testid="admin-genie-toggle"
              onClick={() => setGenieOpen((prev) => !prev)}
            >
              <SparkleIcon size={16} />
              <span>Genie</span>
            </button>
            <button
              type="button"
              className={styles.mobileSectionBtn}
              aria-expanded={mobileMenuOpen}
              aria-controls="admin-mobile-sheet"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
            >
              <span>{activeSection.label}</span>
              <MenuIcon size={17} />
            </button>
            <Link href="/restaurants" className={styles.secondary} aria-label="Back to Twiggy">
              <ArrowLeftIcon size={16} />
              <span className={styles.desktopLabel}>Back to Twiggy</span>
              <span className={styles.mobileLabel}>Back</span>
            </Link>
          </div>
        </div>
      </header>

      <main className={styles.workspace}>
        <div className={styles.pageHeading}>
          <h1>Admin console</h1>
        </div>
        <div className={styles.layout}>
          <nav className={styles.nav} aria-label="Admin sections">
            {SECTIONS.map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" aria-current={section === id ? "true" : undefined}
                onClick={() => selectSection(id)}>
                <Icon size={18} /> {label}
              </button>
            ))}
          </nav>
          <div className={styles.content}>
            {section === "overview" && <Overview token={token} />}
            {section === "statistics" && <AdminStatistics token={token} />}
            {section === "orders" && <AdminOrders token={token} />}
            {section === "order-tracking" && (
              <AdminOrderTracking token={token} standalone={standaloneOrders} />
            )}
            {section === "restaurants" && <AdminRestaurants token={token} currentUserId={user?.id} />}
            {section === "delivery-partners" && <AdminDeliveryPartners token={token} currentUserId={user?.id} />}
            {section === "users" && <AdminUsers token={token} currentUserId={user?.id} />}
            {section === "audit" && <AdminAudit token={token} />}
            {section === "gst-filing" && <AdminGstFiling token={token} />}
            {section === "reviews" && <AdminReviews token={token} />}
            {section === "complaints" && <AdminComplaints token={token} />}
            {section === "ai" && <AdminAi token={token} />}
            {section === "mcp" && <AdminMcpConnections token={token} />}
          </div>
        </div>
      </main>

      <AdminGeniePanel
        token={token}
        open={genieOpen}
        onClose={() => setGenieOpen(false)}
        onOpenMcp={() => selectSection("mcp")}
        onNavigateSection={(next) => selectSection(next)}
      />

      <nav className={`${styles.mobileBottomNav} ${styles.noPrint}`} aria-label="Admin quick navigation">
        {PRIMARY_MOBILE_SECTIONS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            aria-current={section === id ? "true" : undefined}
            onClick={() => selectSection(id)}
          >
            <Icon size={19} />
            <span>{label}</span>
          </button>
        ))}
        <button
          type="button"
          data-active={moreIsActive ? "true" : undefined}
          aria-expanded={mobileMenuOpen}
          aria-controls="admin-mobile-sheet"
          onClick={() => setMobileMenuOpen((prev) => !prev)}
        >
          <MenuIcon size={19} />
          <span>More</span>
        </button>
      </nav>

      {mobileMenuOpen && (
        <div className={`${styles.mobileSheetRoot} ${styles.noPrint}`}>
          <button
            type="button"
            className={styles.mobileSheetBackdrop}
            aria-label="Close navigation menu"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div
            id="admin-mobile-sheet"
            className={styles.mobileSheet}
            role="dialog"
            aria-modal="true"
            aria-label="All admin sections"
          >
            <div className={styles.mobileSheetHandle} aria-hidden="true" />
            <div className={styles.mobileSheetHeader}>
              <h2>Admin sections</h2>
              <button
                type="button"
                className={styles.iconButton}
                aria-label="Close sections menu"
                onClick={() => setMobileMenuOpen(false)}
              >
                <CloseIcon size={19} />
              </button>
            </div>
            <div className={styles.mobileSheetGrid}>
              {SECTIONS.map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  aria-current={section === id ? "true" : undefined}
                  onClick={() => selectSection(id)}
                >
                  <Icon size={18} />
                  <span>{label}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function AdminConsole({
  initialSection = "overview",
  standaloneOrders = false,
}: {
  initialSection?: AdminSectionId;
  standaloneOrders?: boolean;
}) {
  const { access, token, retry } = useAdminAccess();
  if (access === "allowed" && token) {
    return (
      <Dashboard
        key={token}
        token={token}
        initialSection={initialSection}
        standaloneOrders={standaloneOrders}
      />
    );
  }

  return (
    <main className={styles.guard}>
      <div className={styles.card}>
        <span className={styles.brandIcon}><ShieldCheckIcon size={23} /></span>
        <h1>Admin console</h1>
        {access === "checking" && <p role="status">Checking administrator access…</p>}
        {access === "signed-out" && (
          <><p>Sign in to continue.</p><Link className={styles.primary} href="/login">Sign in</Link></>
        )}
        {access === "denied" && (
          <><p>Administrator access is required.</p><Link className={styles.secondary} href="/restaurants">Back to Twiggy</Link></>
        )}
        {access === "error" && (
          <><p role="alert">Administrator access could not be verified.</p>
            <button type="button" className={styles.secondary} onClick={retry}>Try again</button></>
        )}
      </div>
    </main>
  );
}
