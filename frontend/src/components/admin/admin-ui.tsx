"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { CloseIcon, SearchIcon } from "@/components/customer/icons";
import { ApiError, apiFetch, type ApiFetchOptions } from "@/lib/api";
import type { AdminPageResult } from "@/types/admin";
import styles from "./admin.module.css";

export function adminRequest<T>(token: string, path: string, options?: ApiFetchOptions) {
  return apiFetch<T>(`/api/admin${path}`, { ...options, token, cache: "no-store" });
}

export function adminMutation<T>(token: string, path: string, method: string, data?: object) {
  return adminRequest<T>(token, path, {
    method,
    body: data === undefined ? undefined : JSON.stringify(data),
  });
}

export function useAdminResource<T>(token: string, path: string) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{
    token: string;
    path: string;
    revision: number;
    data?: T;
    failed?: boolean;
  } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    adminRequest<T>(token, path, { signal: controller.signal }).then(
      (data) => {
        if (!controller.signal.aborted) setResult({ token, path, revision, data });
      },
      () => {
        if (!controller.signal.aborted) setResult({ token, path, revision, failed: true });
      },
    );
    return () => controller.abort();
  }, [path, revision, token]);

  const matching = result?.token === token && result?.path === path ? result : null;
  const current = matching?.revision === revision ? matching : null;
  return {
    data: current?.data ?? (current ? undefined : matching?.data),
    failed: current?.failed,
    pending: !current,
    reload: () => setRevision((value) => value + 1),
  };
}

export function useAdminDirectory(path: string, filterName: string) {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (query) params.set("q", query);
  if (filter) params.set(filterName, filter);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuery(search.trim());
    setPage(1);
  }

  return {
    search,
    setSearch,
    filter,
    setFilter: (value: string) => {
      setFilter(value);
      setPage(1);
    },
    path: `${path}?${params}`,
    setPage,
    submit,
  };
}

export function DirectoryFilters({
  directory, searchLabel, placeholder, filterLabel, options,
}: {
  directory: ReturnType<typeof useAdminDirectory>;
  searchLabel: string;
  placeholder: string;
  filterLabel: string;
  options: readonly (readonly [string, string])[];
}) {
  return (
    <form className={styles.filters} onSubmit={directory.submit}>
      <label className={styles.searchField}>
        <span className="sr-only">{searchLabel}</span>
        <SearchIcon size={17} />
        <input type="search" value={directory.search} maxLength={120} placeholder={placeholder}
          onChange={(event) => directory.setSearch(event.target.value)} />
      </label>
      <button type="submit" className={styles.secondary}>Search</button>
      <label className={styles.filterField}>
        <span>{filterLabel}</span>
        <select value={directory.filter} onChange={(event) => directory.setFilter(event.target.value)}>
          {options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
    </form>
  );
}

export function Pager<T>({ result, onPage, pending }: {
  result: AdminPageResult<T>;
  onPage: (page: number) => void;
  pending: boolean;
}) {
  const { page, page_size: pageSize, total, items } = result;
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  const firstItem = items.length ? (page - 1) * pageSize + 1 : 0;
  const lastItem = firstItem ? firstItem + items.length - 1 : 0;

  return (
    <footer className={styles.pager}>
      <span>{firstItem ? `${firstItem}–${lastItem} of ${formatCount(total)}` : `${formatCount(total)} results`}</span>
      <div className={styles.actions}>
        <button type="button" className={styles.secondary} disabled={pending || page <= 1}
          onClick={() => onPage(page - 1)}>Previous</button>
        <span>Page {page} of {lastPage}</span>
        <button type="button" className={styles.secondary} disabled={pending || page >= lastPage}
          onClick={() => onPage(page + 1)}>Next</button>
      </div>
    </footer>
  );
}

export function RequestError({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div className={styles.empty}>
      <p role="alert">{message}</p>
      <button type="button" className={styles.secondary} onClick={retry}>Try again</button>
    </div>
  );
}

export function Badge({ children, tone = "neutral" }: {
  children: ReactNode;
  tone?: "neutral" | "accent" | "danger" | "brand";
}) {
  return <span className={`${styles.badge} ${styles[tone]}`}>{children}</span>;
}

export function AdminDialog({ title, onClose, busy, children }: {
  title: string;
  onClose: () => void;
  busy?: boolean;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);

  return (
    <dialog ref={ref} className={styles.dialog} aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}>
      <div className={styles.dialogTitle}>
        <h2>{title}</h2>
        <button type="button" className={styles.iconButton} onClick={onClose} disabled={busy} aria-label="Close dialog">
          <CloseIcon size={19} />
        </button>
      </div>
      {children}
    </dialog>
  );
}

export function ActionDialog({ title, description, action, danger, onClose, onConfirm, failure }: {
  title: string;
  description: string;
  action: string;
  danger?: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void>;
  failure: string;
}) {
  const [busy, setBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  async function confirm() {
    setBusy(true);
    setErrorMessage("");
    try {
      await onConfirm();
    } catch (err) {
      setErrorMessage(err instanceof ApiError && err.message ? err.message : failure);
      setBusy(false);
    }
  }

  return (
    <AdminDialog title={title} onClose={onClose} busy={busy}>
      <p>{description}</p>
      {errorMessage && <p className={styles.error} role="alert">{errorMessage}</p>}
      <div className={styles.dialogActions}>
        <button type="button" className={styles.secondary} disabled={busy} onClick={onClose}>Cancel</button>
        <button type="button" className={danger ? styles.destructive : styles.primary} disabled={busy}
          onClick={() => void confirm()}>{busy ? "Saving…" : action}</button>
      </div>
    </AdminDialog>
  );
}

const countFormat = new Intl.NumberFormat("en-IN");
const dateFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" });

export function formatCount(count: number | null) {
  return count === null ? "—" : countFormat.format(count);
}

export function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : dateFormat.format(date);
}

export function formatLabel(value: string) {
  const words = value.toLowerCase().replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
