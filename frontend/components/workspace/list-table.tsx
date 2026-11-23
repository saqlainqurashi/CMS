"use client";
import { useDeferredValue, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { EmptyState, SearchInput } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";

export type Column<T> = {
  key: string;
  header: string;
  cell: (row: T) => React.ReactNode;
  /** Presence makes the column sortable. */
  sort?: (a: T, b: T) => number;
  align?: "right";
};

export type TableFilter<T> = {
  id: string;
  label: string;
  options: string[];
  match: (row: T, value: string) => boolean;
};

/**
 * Client-side table with search, select filters, sorting and pagination.
 * Intended for the small fictional datasets in this phase; the backend phase replaces it with server-side
 * queries behind the same props shape.
 */
export function ListTable<T>({
  rows,
  columns,
  rowKey,
  label,
  searchText,
  searchPlaceholder = "Search…",
  filters = [],
  pageSize = 10,
  onRowClick,
  toolbar,
  emptyMessage,
  initialSort,
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  label: string;
  searchText?: (row: T) => string;
  searchPlaceholder?: string;
  filters?: TableFilter<T>[];
  pageSize?: number;
  onRowClick?: (row: T) => void;
  toolbar?: React.ReactNode;
  emptyMessage?: string;
  initialSort?: { key: string; dir: "asc" | "desc" };
}) {
  const [query, setQuery] = useState("");
  const deferred = useDeferredValue(query);
  const [active, setActive] = useState<Record<string, string>>({});
  const [sort, setSort] = useState(initialSort);
  const [page, setPage] = useState(1);

  const filtered = useMemo(() => {
    const q = deferred.trim().toLowerCase();
    let out = rows;
    if (q && searchText)
      out = out.filter((r) => searchText(r).toLowerCase().includes(q));
    for (const f of filters) {
      const v = active[f.id];
      if (v) out = out.filter((r) => f.match(r, v));
    }
    const col = columns.find((c) => c.key === sort?.key);
    if (col?.sort && sort) {
      const dir = sort.dir === "asc" ? 1 : -1;
      out = [...out].sort((a, b) => col.sort!(a, b) * dir);
    }
    return out;
  }, [rows, deferred, active, sort, columns, filters, searchText]);

  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const current = Math.min(page, pages);
  const visible = filtered.slice((current - 1) * pageSize, current * pageSize);
  const reset = () => setPage(1);

  return (
    <>
      {(searchText || filters.length > 0 || toolbar) && (
        <div className="filter-toolbar">
          {searchText && (
            <SearchInput
              value={query}
              onChange={(v) => {
                setQuery(v);
                reset();
              }}
              placeholder={searchPlaceholder}
            />
          )}
          <div className="filters">
            {filters.map((f) => (
              <select
                key={f.id}
                aria-label={f.label}
                value={active[f.id] ?? ""}
                onChange={(e) => {
                  setActive({ ...active, [f.id]: e.target.value });
                  reset();
                }}
              >
                <option value="">{f.label}: All</option>
                {f.options.map((o) => (
                  <option key={o}>{o}</option>
                ))}
              </select>
            ))}
            {toolbar}
          </div>
        </div>
      )}
      {visible.length === 0 ? (
        <EmptyState message={emptyMessage} />
      ) : (
        <div className="table-scroll">
          <table aria-label={label}>
            <thead>
              <tr>
                {columns.map((c) => {
                  const dir = sort?.key === c.key ? sort.dir : undefined;
                  return (
                    <th
                      key={c.key}
                      className={c.align === "right" ? "ws-right" : undefined}
                      aria-sort={
                        dir
                          ? dir === "asc"
                            ? "ascending"
                            : "descending"
                          : undefined
                      }
                    >
                      {c.sort ? (
                        <button
                          className="sort-button"
                          onClick={() => {
                            setSort({
                              key: c.key,
                              dir: dir === "asc" ? "desc" : "asc",
                            });
                            reset();
                          }}
                        >
                          {c.header}
                          {dir === "asc" ? (
                            <ArrowUp size={13} />
                          ) : dir === "desc" ? (
                            <ArrowDown size={13} />
                          ) : (
                            <ArrowUpDown size={13} />
                          )}
                        </button>
                      ) : (
                        c.header
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {visible.map((row) => (
                <tr
                  key={rowKey(row)}
                  className={onRowClick ? "ws-row-click" : undefined}
                  tabIndex={onRowClick ? 0 : undefined}
                  onClick={
                    onRowClick
                      ? (e) => {
                          if (
                            !(e.target as HTMLElement).closest(
                              "a,button,input,select",
                            )
                          )
                            onRowClick(row);
                        }
                      : undefined
                  }
                  onKeyDown={
                    onRowClick
                      ? (e) => {
                          if (e.key === "Enter" && e.target === e.currentTarget)
                            onRowClick(row);
                        }
                      : undefined
                  }
                >
                  {columns.map((c) => (
                    <td
                      key={c.key}
                      className={c.align === "right" ? "ws-right" : undefined}
                    >
                      {c.cell(row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="table-footer">
        <span aria-live="polite">
          {filtered.length === 0
            ? "0 records"
            : `${(current - 1) * pageSize + 1}–${Math.min(current * pageSize, filtered.length)} of ${filtered.length} records`}
        </span>
        {pages > 1 && (
          <div className="pagination">
            <Button
              variant="outline"
              size="sm"
              disabled={current === 1}
              onClick={() => setPage(current - 1)}
              aria-label="Previous page"
            >
              <ChevronLeft size={15} />
            </Button>
            <span>
              Page {current} of {pages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={current === pages}
              onClick={() => setPage(current + 1)}
              aria-label="Next page"
            >
              <ChevronRight size={15} />
            </Button>
          </div>
        )}
      </div>
    </>
  );
}
