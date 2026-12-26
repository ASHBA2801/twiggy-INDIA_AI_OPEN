"use client";

import { useState, type FormEvent } from "react";
import { PlusIcon, SearchIcon, StarIcon } from "@/components/customer/icons";
import type {
  AdminComplaint, AdminComplaintDetail, AdminPageResult, AdminReview, AdminUser,
} from "@/types/admin";
import type { SupportTicketStatus } from "@/types/customer";
import {
  ActionDialog, AdminDialog, Badge, DirectoryFilters, Pager, RequestError,
  adminMutation, formatDate, formatLabel, useAdminDirectory, useAdminResource,
} from "./admin-ui";
import {
  CreateRestaurantOwnerDialog,
  CreateUserDialog,
  EditUserDialog,
  TemporaryPasswordNotice,
  type TemporaryCredentialBanner,
} from "./admin-user-dialogs";
import styles from "./admin.module.css";

const USER_FILTERS = [["", "All accounts"], ["true", "Active"], ["false", "Disabled"]] as const;
const ACCOUNT_TYPE_FILTERS = [
  ["", "All types"],
  ["CUSTOMER", "Customer"],
  ["RESTAURANT", "Restaurant"],
  ["DELIVERY_PARTNER", "Delivery partner"],
  ["CUSTOMER_RELATIONSHIP_MANAGER", "CRM Manager"],
  ["CUSTOMER_RELATIONSHIP_AGENT", "CRM Agent"],
] as const;
const REVIEW_FILTERS = [
  ["", "All ratings"], ["5", "5 stars"], ["4", "4 stars"], ["3", "3 stars"], ["2", "2 stars"], ["1", "1 star"],
] as const;
const COMPLAINT_FILTERS = [
  ["", "All statuses"], ["OPEN", "Open"], ["IN_REVIEW", "In review"], ["RESOLVED", "Resolved"],
] as const;

export function AdminUsers({ token, currentUserId }: { token: string; currentUserId?: string }) {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [accountTypeFilter, setAccountTypeFilter] = useState("");
  const [page, setPage] = useState(1);

  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (query) params.set("q", query);
  if (statusFilter) params.set("is_active", statusFilter);
  if (accountTypeFilter) params.set("account_type", accountTypeFilter);
  const path = `/users?${params}`;

  const { data, failed, pending, reload } = useAdminResource<AdminPageResult<AdminUser>>(token, path);
  const [creatingUser, setCreatingUser] = useState(false);
  const [creatingRestaurant, setCreatingRestaurant] = useState(false);
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [target, setTarget] = useState<AdminUser | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AdminUser | null>(null);
  const [notice, setNotice] = useState("");
  const [credential, setCredential] = useState<TemporaryCredentialBanner | null>(null);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuery(search.trim());
    setPage(1);
  }

  async function changeStatus(user: AdminUser) {
    const updated = await adminMutation<AdminUser>(token, `/users/${encodeURIComponent(user.id)}`, "PATCH", {
      is_active: !user.is_active,
    });
    setTarget(null);
    setNotice(`${user.email} was ${updated.is_active ? "reactivated" : "disabled"}.`);
    reload();
  }

  async function deleteUser(user: AdminUser) {
    await adminMutation(token, `/users/${encodeURIComponent(user.id)}`, "DELETE");
    setDeleteTarget(null);
    setNotice(`${user.email} was deleted.`);
    reload();
  }

  return (
    <section className={styles.section} aria-labelledby="users-heading">
      <div className={styles.sectionHeading}>
        <div>
          <h2 id="users-heading">Users</h2>
          <p>Manage all accounts across Twiggy, or create a restaurant and owner account.</p>
        </div>
        <div className={styles.actions}>
          <button type="button" className={styles.secondary} onClick={() => setCreatingUser(true)}>
            <PlusIcon size={15} /> New user
          </button>
          <button type="button" className={styles.primary} onClick={() => setCreatingRestaurant(true)}>
            <PlusIcon size={15} /> New restaurant &amp; owner
          </button>
        </div>
      </div>

      <form className={styles.filters} onSubmit={submitSearch}>
        <label className={styles.searchField}>
          <span className="sr-only">Search users</span>
          <SearchIcon size={17} />
          <input
            type="search"
            value={search}
            maxLength={120}
            placeholder="Search by name or email"
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        <button type="submit" className={styles.secondary}>Search</button>
        <label className={styles.filterField}>
          <span>Status</span>
          <select
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
            }}
          >
            {USER_FILTERS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label className={styles.filterField}>
          <span>Account type</span>
          <select
            value={accountTypeFilter}
            onChange={(event) => {
              setAccountTypeFilter(event.target.value);
              setPage(1);
            }}
          >
            {ACCOUNT_TYPE_FILTERS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
      </form>

      {credential && (
        <TemporaryPasswordNotice
          credential={credential}
          onDismiss={() => setCredential(null)}
        />
      )}
      {notice && <p className={styles.notice} role="status">{notice}</p>}

      <div className={styles.surface} aria-busy={pending}>
        {failed && <RequestError message="Users could not be loaded." retry={reload} />}
        {pending && !data && <p className={styles.empty} role="status">Loading users…</p>}
        {data && (
          <>
            {data.items.length === 0 ? <p className={styles.empty}>No users match your filters.</p> : (
              <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="User accounts">
                <table className={`${styles.table} ${styles.responsiveTable}`}>
                  <thead><tr><th scope="col">Account</th><th scope="col">Account type</th>
                    <th scope="col">Status</th><th scope="col">Joined</th><th scope="col">Actions</th></tr></thead>
                  <tbody>
                    {data.items.map((user) => {
                      const isSelf = user.id === currentUserId;
                      const isProtectedAdmin = user.is_admin && user.is_active;
                      return (
                        <tr key={user.id}>
                          <th scope="row">
                            <strong>{user.full_name || user.email}</strong>
                            {user.full_name && <span className={styles.secondaryLine}>{user.email}</span>}
                            {user.phone && <span className={styles.secondaryLine}>{user.phone}</span>}
                            {user.is_admin && (
                              <div className={styles.badgeGroup}>
                                <Badge tone="accent">Administrator</Badge>
                              </div>
                            )}
                          </th>
                          <td data-label="Account type">{formatLabel(user.account_type)}</td>
                          <td data-label="Status">
                            <Badge tone={user.is_active ? "brand" : "neutral"}>
                              {user.is_active ? "Active" : "Disabled"}
                            </Badge>
                          </td>
                          <td data-label="Joined"><time dateTime={user.created_at}>{formatDate(user.created_at)}</time></td>
                          <td data-label="Actions" data-actions="true">
                            <div className={styles.rowActions}>
                              <button
                                type="button"
                                className={styles.secondary}
                                disabled={pending}
                                aria-label={`Edit ${user.email}`}
                                onClick={() => setEditing(user)}
                              >
                                Edit
                              </button>
                              {isSelf ? (
                                <span className={styles.muted}>Your account</span>
                              ) : isProtectedAdmin ? (
                                <span className={styles.muted}>Protected account</span>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    className={styles.secondary}
                                    disabled={pending}
                                    aria-label={`${user.is_active ? "Disable" : "Reactivate"} ${user.email}`}
                                    onClick={() => setTarget(user)}
                                  >
                                    {user.is_active ? "Disable" : "Reactivate"}
                                  </button>
                                  <button
                                    type="button"
                                    className={styles.dangerLink}
                                    disabled={pending}
                                    aria-label={`Delete ${user.email}`}
                                    onClick={() => setDeleteTarget(user)}
                                  >
                                    Delete
                                  </button>
                                </>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <Pager result={data} pending={pending} onPage={setPage} />
          </>
        )}
      </div>

      {creatingUser && (
        <CreateUserDialog
          token={token}
          onClose={() => setCreatingUser(false)}
          onCreated={(result) => {
            setCreatingUser(false);
            setNotice(`${result.user.email} was created.`);
            setCredential({
              title: "User account created",
              email: result.user.email,
              temporaryPassword: result.temporary_password,
            });
            reload();
          }}
        />
      )}

      {creatingRestaurant && (
        <CreateRestaurantOwnerDialog
          token={token}
          onClose={() => setCreatingRestaurant(false)}
          onCreated={(result) => {
            setCreatingRestaurant(false);
            setNotice(`${result.restaurant.name} and owner ${result.owner.email} were created.`);
            setCredential({
              title: "Restaurant & owner account created",
              email: result.owner.email,
              temporaryPassword: result.temporary_password,
            });
            reload();
          }}
        />
      )}

      {editing && (
        <EditUserDialog
          token={token}
          user={editing}
          isSelf={editing.id === currentUserId}
          onClose={() => setEditing(null)}
          onUpdated={(updated, newPassword) => {
            setEditing(null);
            setNotice(`${updated.email} was updated.`);
            if (newPassword) {
              setCredential({
                title: "Temporary password reset",
                email: updated.email,
                temporaryPassword: newPassword,
              });
            }
            reload();
          }}
        />
      )}

      {target && (
        <ActionDialog title={target.is_active ? "Disable account?" : "Reactivate account?"}
          description={target.is_active
            ? `Disable sign-in and end all active sessions for ${target.email}?`
            : `Restore sign-in access for ${target.email}?`}
          action={target.is_active ? "Disable account" : "Reactivate account"} danger={target.is_active}
          onClose={() => setTarget(null)} onConfirm={() => changeStatus(target)}
          failure="The account could not be updated. Refresh the list or try again." />
      )}

      {deleteTarget && (
        <ActionDialog
          title="Delete account?"
          description={`Permanently delete ${deleteTarget.email}? This ends all active sessions and removes their account from Twiggy.`}
          action="Delete account"
          danger
          onClose={() => setDeleteTarget(null)}
          onConfirm={() => deleteUser(deleteTarget)}
          failure="The account could not be deleted. Refresh the list or try again."
        />
      )}
    </section>
  );
}

export function AdminReviews({ token }: { token: string }) {
  const directory = useAdminDirectory("/reviews", "rating");
  const { data, failed, pending, reload } = useAdminResource<AdminPageResult<AdminReview>>(token, directory.path);

  return (
    <section className={styles.section} aria-labelledby="reviews-heading">
      <div className={styles.sectionHeading}>
        <div><h2 id="reviews-heading">Reviews</h2><p>Read customer feedback and filter by rating.</p></div>
      </div>
      <DirectoryFilters directory={directory} searchLabel="Search reviews" placeholder="Search reviews"
        filterLabel="Rating" options={REVIEW_FILTERS} />
      <div className={styles.surface} aria-busy={pending}>
        {failed && <RequestError message="Reviews could not be loaded." retry={reload} />}
        {pending && !data && <p className={styles.empty} role="status">Loading reviews…</p>}
        {data && (
          <>
            {data.items.length === 0 ? <p className={styles.empty}>No reviews match your filters.</p> : (
              <ul className={styles.recordList}>
                {data.items.map((review) => (
                  <li className={styles.record} key={review.id}>
                    <div className={styles.recordHeading}>
                      <div><h3>{review.restaurant_name}</h3>
                        <p className={styles.muted}>{review.customer_name} · <time dateTime={review.created_at}>{formatDate(review.created_at)}</time></p>
                      </div>
                      <Badge tone="accent"><StarIcon size={14} /> <span aria-label={`${review.rating} out of 5 stars`}>{review.rating} / 5</span></Badge>
                    </div>
                    {review.dish_highlight && <strong className={styles.dishHighlight}>{review.dish_highlight}</strong>}
                    <p className={styles.recordText}>{review.comment || "No written comment."}</p>
                  </li>
                ))}
              </ul>
            )}
            <Pager result={data} pending={pending} onPage={directory.setPage} />
          </>
        )}
      </div>
    </section>
  );
}

function ComplaintStatus({ status }: { status: SupportTicketStatus }) {
  return <Badge tone={status === "OPEN" ? "brand" : status === "IN_REVIEW" ? "accent" : "neutral"}>{formatLabel(status)}</Badge>;
}

function ComplaintDetail({ token, id, onClose, onUpdated }: {
  token: string;
  id: string;
  onClose: () => void;
  onUpdated: () => void;
}) {
  const path = `/complaints/${encodeURIComponent(id)}`;
  const { data, failed, pending, reload } = useAdminResource<AdminComplaintDetail>(token, path);
  const [updated, setUpdated] = useState<AdminComplaintDetail | null>(null);
  const ticket = updated ?? data;
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [nextStatus, setNextStatus] = useState<"IN_REVIEW" | "RESOLVED" | "">("");
  const [resolution, setResolution] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!nextStatus || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await adminMutation<AdminComplaintDetail>(token, path, "PATCH", {
        status: nextStatus,
        ...(resolution.trim() ? { resolution_note: resolution.trim() } : {}),
      });
      setUpdated(result);
      setNextStatus("");
      setResolution("");
      setNotice(`Complaint marked ${formatLabel(result.status).toLowerCase()}.`);
      onUpdated();
    } catch {
      setError("The complaint could not be updated. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AdminDialog title={ticket?.subject ?? "Complaint details"} onClose={onClose} busy={busy}>
      {failed && <RequestError message="The complaint could not be loaded." retry={reload} />}
      {pending && !ticket && <p role="status">Loading complaint…</p>}
      {ticket && (
        <>
          <div className={styles.recordMeta}>
            <ComplaintStatus status={ticket.status} />
            <span>{formatLabel(ticket.issue_category)}</span>
            {ticket.restaurant_name && <span>{ticket.restaurant_name}</span>}
          </div>
          <p className={styles.recordText}>{ticket.description}</p>
          <dl className={styles.ticketMeta}>
            <div><dt>Requested resolution</dt><dd>{formatLabel(ticket.requested_resolution)}</dd></div>
            {ticket.order_id && <div><dt>Order</dt><dd>{ticket.order_id}</dd></div>}
          </dl>

          <h3>Progress</h3>
          <ol className={styles.progress}>
            {ticket.timeline.map((step) => (
              <li key={step.key} data-completed={step.completed} aria-current={step.active ? "step" : undefined}>
                {step.label}
              </li>
            ))}
          </ol>

          <h3>Activity</h3>
          {ticket.events.length ? <ol className={styles.timeline}>
            {ticket.events.map((event) => (
              <li key={event.id}>
                <div><strong>{event.actor_label}</strong><time dateTime={event.created_at}>{formatDate(event.created_at)}</time></div>
                <p className={styles.recordText}>{event.message}</p>
              </li>
            ))}
          </ol> : <p className={styles.muted}>No activity recorded.</p>}
          {ticket.resolution_note && (
            <div className={styles.notice}><strong>Resolution note</strong><p className={styles.recordText}>{ticket.resolution_note}</p></div>
          )}

          {notice && <p role="status" className={styles.notice}>{notice}</p>}
          {ticket.status !== "RESOLVED" && (
            <form className={styles.form} onSubmit={(event) => void save(event)}>
              <label>Update status
                <select value={nextStatus} disabled={busy} onChange={(event) => {
                  const value = event.target.value;
                  setNextStatus(value === "IN_REVIEW" || value === "RESOLVED" ? value : "");
                }}>
                  <option value="">Select a status</option>
                  {ticket.status === "OPEN" && <option value="IN_REVIEW">In review</option>}
                  <option value="RESOLVED">Resolved</option>
                </select>
              </label>
              {nextStatus === "RESOLVED" && (
                <label>Resolution note (optional)
                  <textarea value={resolution} onChange={(event) => setResolution(event.target.value)}
                    disabled={busy} rows={3} maxLength={500} />
                </label>
              )}
              {error && <p role="alert" className={styles.error}>{error}</p>}
              <div className={styles.dialogActions}>
                <button type="submit" className={styles.primary} disabled={!nextStatus || busy}>
                  {busy ? "Saving…" : "Save status"}
                </button>
              </div>
            </form>
          )}
        </>
      )}
    </AdminDialog>
  );
}

export function AdminComplaints({ token }: { token: string }) {
  const directory = useAdminDirectory("/complaints", "status");
  const { data, failed, pending, reload } = useAdminResource<AdminPageResult<AdminComplaint>>(token, directory.path);
  const [complaintId, setComplaintId] = useState<string | null>(null);

  return (
    <section className={styles.section} aria-labelledby="complaints-heading">
      <div className={styles.sectionHeading}>
        <div><h2 id="complaints-heading">Complaints</h2><p>Review support activity and update complaint status.</p></div>
      </div>
      <DirectoryFilters directory={directory} searchLabel="Search complaints" placeholder="Search complaints"
        filterLabel="Status" options={COMPLAINT_FILTERS} />
      <div className={styles.surface} aria-busy={pending}>
        {failed && <RequestError message="Complaints could not be loaded." retry={reload} />}
        {pending && !data && <p className={styles.empty} role="status">Loading complaints…</p>}
        {data && (
          <>
            {data.items.length === 0 ? <p className={styles.empty}>No complaints match your filters.</p> : (
              <ul className={styles.recordList}>
                {data.items.map((item) => (
                  <li className={styles.record} key={item.id}>
                    <div className={styles.recordHeading}>
                      <div><h3>{item.subject}</h3>
                        <p className={styles.muted}>{[item.restaurant_name, formatLabel(item.issue_category)].filter(Boolean).join(" · ")}</p>
                      </div>
                      <ComplaintStatus status={item.status} />
                    </div>
                    <div className={styles.recordHeading}>
                      <time className={styles.muted} dateTime={item.updated_at}>Updated {formatDate(item.updated_at)}</time>
                      <button type="button" className={styles.secondary}
                        aria-label={`View complaint ${item.subject}`} onClick={() => setComplaintId(item.id)}>View complaint</button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <Pager result={data} pending={pending} onPage={directory.setPage} />
          </>
        )}
      </div>
      {complaintId && <ComplaintDetail key={complaintId} id={complaintId} token={token}
        onClose={() => setComplaintId(null)} onUpdated={reload} />}
    </section>
  );
}
