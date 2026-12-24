"use client";

import { useState } from "react";
import { ArrowLeftIcon, PlusIcon } from "@/components/customer/icons";
import type {
  AdminPageResult,
  AdminRestaurant,
  AdminRestaurantUser,
  AdminUser,
} from "@/types/admin";
import {
  ActionDialog,
  Badge,
  DirectoryFilters,
  Pager,
  RequestError,
  adminMutation,
  formatDate,
  formatLabel,
  useAdminDirectory,
  useAdminResource,
} from "./admin-ui";
import {
  CreateRestaurantOwnerDialog,
  CreateUserDialog,
  EditUserDialog,
  TemporaryPasswordNotice,
  type TemporaryCredentialBanner,
} from "./admin-user-dialogs";
import styles from "./admin.module.css";

const RESTAURANT_FILTERS = [
  ["", "All restaurants"],
  ["true", "Open"],
  ["false", "Closed"],
] as const;

const ROLE_FILTERS = [
  ["", "All roles"],
  ["OWNER", "Owner"],
  ["HANDLER", "Handler"],
] as const;

function RestaurantUsersView({
  token,
  restaurant,
  currentUserId,
  onBack,
  onRosterChanged,
}: {
  token: string;
  restaurant: AdminRestaurant;
  currentUserId?: string;
  onBack: () => void;
  onRosterChanged: () => void;
}) {
  const directory = useAdminDirectory(
    `/restaurants/${encodeURIComponent(restaurant.id)}/users`,
    "role",
  );
  const { data, failed, pending, reload } = useAdminResource<AdminPageResult<AdminRestaurantUser>>(
    token,
    directory.path,
  );
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<AdminRestaurantUser | null>(null);
  const [statusTarget, setStatusTarget] = useState<AdminRestaurantUser | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AdminRestaurantUser | null>(null);
  const [notice, setNotice] = useState("");
  const [credential, setCredential] = useState<TemporaryCredentialBanner | null>(null);

  function refreshAll() {
    reload();
    onRosterChanged();
  }

  async function changeStatus(user: AdminRestaurantUser) {
    const updated = await adminMutation<AdminUser>(
      token,
      `/users/${encodeURIComponent(user.id)}`,
      "PATCH",
      { is_active: !user.is_active },
    );
    setStatusTarget(null);
    setNotice(`${user.email} was ${updated.is_active ? "reactivated" : "disabled"}.`);
    refreshAll();
  }

  async function deleteUser(user: AdminRestaurantUser) {
    await adminMutation(token, `/users/${encodeURIComponent(user.id)}`, "DELETE");
    setDeleteTarget(null);
    setNotice(`${user.email} was deleted.`);
    refreshAll();
  }

  return (
    <section className={styles.section} aria-labelledby="restaurant-users-heading">
      <div className={styles.breadcrumbBar}>
        <button type="button" className={styles.secondary} onClick={onBack}>
          <ArrowLeftIcon size={15} /> Back to restaurants
        </button>
        <button type="button" className={styles.primary} onClick={() => setCreating(true)}>
          <PlusIcon size={15} /> Add restaurant user
        </button>
      </div>

      <div className={styles.sectionHeading}>
        <div>
          <h2 id="restaurant-users-heading">{restaurant.name}</h2>
          <p>Manage owners and kitchen handlers assigned to this restaurant.</p>
        </div>
      </div>

      <div className={styles.restaurantSummary}>
        <Badge tone={restaurant.is_open ? "brand" : "neutral"}>
          {restaurant.is_open ? "Open" : "Closed"}
        </Badge>
        {restaurant.is_pure_veg && <Badge tone="accent">Pure veg</Badge>}
        <span>
          <strong>Locality:</strong> {restaurant.locality}
        </span>
        <span>
          <strong>Cuisines:</strong> {restaurant.cuisine_tags.join(", ") || "—"}
        </span>
        <span>
          <strong>FSSAI:</strong> {restaurant.fssai_license || "—"}
        </span>
      </div>

      <DirectoryFilters
        directory={directory}
        searchLabel="Search restaurant users"
        placeholder="Search by name, email, or station"
        filterLabel="Role"
        options={ROLE_FILTERS}
      />

      {credential && (
        <TemporaryPasswordNotice
          credential={credential}
          onDismiss={() => setCredential(null)}
        />
      )}
      {notice && <p className={styles.notice} role="status">{notice}</p>}

      <div className={styles.surface} aria-busy={pending}>
        {failed && <RequestError message="Restaurant users could not be loaded." retry={reload} />}
        {pending && !data && <p className={styles.empty} role="status">Loading restaurant users…</p>}
        {data && (
          <>
            {data.items.length === 0 ? (
              <p className={styles.empty}>No users are assigned to this restaurant yet.</p>
            ) : (
              <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Restaurant users">
                <table className={`${styles.table} ${styles.responsiveTable}`}>
                  <thead>
                    <tr>
                      <th scope="col">Account</th>
                      <th scope="col">Role</th>
                      <th scope="col">Status</th>
                      <th scope="col">Joined</th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((user) => {
                      const isSelf = user.id === currentUserId;
                      const isProtectedAdmin = user.is_admin && user.is_active;
                      return (
                        <tr key={user.membership_id}>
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
                          <td data-label="Role">
                            <div>
                              <Badge tone={user.membership_role === "OWNER" ? "brand" : "neutral"}>
                                {formatLabel(user.membership_role)}
                              </Badge>
                              {user.station_label && (
                                <span className={styles.secondaryLine}>{user.station_label}</span>
                              )}
                            </div>
                          </td>
                          <td data-label="Status">
                            <Badge tone={user.is_active ? "brand" : "neutral"}>
                              {user.is_active ? "Active" : "Disabled"}
                            </Badge>
                          </td>
                          <td data-label="Joined">
                            <time dateTime={user.created_at}>{formatDate(user.created_at)}</time>
                          </td>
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
                                <span className={styles.muted}>Protected</span>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    className={styles.secondary}
                                    disabled={pending}
                                    aria-label={`${user.is_active ? "Disable" : "Reactivate"} ${user.email}`}
                                    onClick={() => setStatusTarget(user)}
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
            <Pager result={data} pending={pending} onPage={directory.setPage} />
          </>
        )}
      </div>

      {creating && (
        <CreateUserDialog
          token={token}
          defaultAccountType="RESTAURANT"
          defaultRestaurantId={restaurant.id}
          defaultRestaurantName={restaurant.name}
          onClose={() => setCreating(false)}
          onCreated={(result) => {
            setCreating(false);
            setNotice(`${result.user.email} was added to ${restaurant.name}.`);
            setCredential({
              title: "Restaurant user created",
              email: result.user.email,
              temporaryPassword: result.temporary_password,
            });
            refreshAll();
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
            refreshAll();
          }}
        />
      )}

      {statusTarget && (
        <ActionDialog
          title={statusTarget.is_active ? "Disable account?" : "Reactivate account?"}
          description={
            statusTarget.is_active
              ? `Disable sign-in and end all active sessions for ${statusTarget.email}?`
              : `Restore sign-in access for ${statusTarget.email}?`
          }
          action={statusTarget.is_active ? "Disable account" : "Reactivate account"}
          danger={statusTarget.is_active}
          onClose={() => setStatusTarget(null)}
          onConfirm={() => changeStatus(statusTarget)}
          failure="The account could not be updated. Refresh the list or try again."
        />
      )}

      {deleteTarget && (
        <ActionDialog
          title="Delete account?"
          description={`Permanently delete ${deleteTarget.email}? This ends their active sessions and removes their account from ${restaurant.name}.`}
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

export function AdminRestaurants({
  token,
  currentUserId,
}: {
  token: string;
  currentUserId?: string;
}) {
  const directory = useAdminDirectory("/restaurants", "is_open");
  const { data, failed, pending, reload } = useAdminResource<AdminPageResult<AdminRestaurant>>(
    token,
    directory.path,
  );
  const [selectedRestaurant, setSelectedRestaurant] = useState<AdminRestaurant | null>(null);
  const [creatingRestaurant, setCreatingRestaurant] = useState(false);
  const [notice, setNotice] = useState("");
  const [credential, setCredential] = useState<TemporaryCredentialBanner | null>(null);

  if (selectedRestaurant) {
    return (
      <RestaurantUsersView
        key={selectedRestaurant.id}
        token={token}
        restaurant={selectedRestaurant}
        currentUserId={currentUserId}
        onBack={() => setSelectedRestaurant(null)}
        onRosterChanged={reload}
      />
    );
  }

  return (
    <section className={styles.section} aria-labelledby="restaurants-heading">
      <div className={styles.sectionHeading}>
        <div>
          <h2 id="restaurants-heading">Restaurants</h2>
          <p>Select a restaurant to view and manage its assigned users, or create a new restaurant and owner.</p>
        </div>
        <button
          type="button"
          className={styles.primary}
          onClick={() => setCreatingRestaurant(true)}
        >
          <PlusIcon size={15} /> New restaurant &amp; owner
        </button>
      </div>

      <DirectoryFilters
        directory={directory}
        searchLabel="Search restaurants"
        placeholder="Search by name, locality, or cuisine"
        filterLabel="Status"
        options={RESTAURANT_FILTERS}
      />

      {credential && (
        <TemporaryPasswordNotice
          credential={credential}
          onDismiss={() => setCredential(null)}
        />
      )}
      {notice && <p className={styles.notice} role="status">{notice}</p>}

      <div className={styles.surface} aria-busy={pending}>
        {failed && <RequestError message="Restaurants could not be loaded." retry={reload} />}
        {pending && !data && <p className={styles.empty} role="status">Loading restaurants…</p>}
        {data && (
          <>
            {data.items.length === 0 ? (
              <p className={styles.empty}>No restaurants match your filters.</p>
            ) : (
              <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Restaurants">
                <table className={`${styles.table} ${styles.responsiveTable}`}>
                  <thead>
                    <tr>
                      <th scope="col">Restaurant</th>
                      <th scope="col">Locality</th>
                      <th scope="col">Status</th>
                      <th scope="col">Users</th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((rest) => (
                      <tr key={rest.id}>
                        <th scope="row">
                          <strong>{rest.name}</strong>
                          <span className={styles.secondaryLine}>
                            {rest.cuisine_tags.join(", ") || "—"}
                          </span>
                          {rest.is_pure_veg && (
                            <div className={styles.badgeGroup}>
                              <Badge tone="accent">Pure veg</Badge>
                            </div>
                          )}
                        </th>
                        <td data-label="Locality">{rest.locality}</td>
                        <td data-label="Status">
                          <Badge tone={rest.is_open ? "brand" : "neutral"}>
                            {rest.is_open ? "Open" : "Closed"}
                          </Badge>
                        </td>
                        <td data-label="Users">
                          <div>
                            <strong>{rest.users_count}</strong>
                            <span className={styles.secondaryLine}>
                              {rest.owners_count} {rest.owners_count === 1 ? "owner" : "owners"} ·{" "}
                              {rest.handlers_count} {rest.handlers_count === 1 ? "handler" : "handlers"}
                            </span>
                          </div>
                        </td>
                        <td data-label="Actions" data-actions="true">
                          <button
                            type="button"
                            className={styles.secondary}
                            aria-label={`View users for ${rest.name}`}
                            onClick={() => setSelectedRestaurant(rest)}
                          >
                            View users
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager result={data} pending={pending} onPage={directory.setPage} />
          </>
        )}
      </div>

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
    </section>
  );
}
