"use client";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";

/** Table footer with a record range and previous/next controls (same look as the other list tables). `page` is 1-based. */
export function Pager({
  total,
  page,
  pageSize,
  onPage,
  noun = "records",
}: {
  total: number;
  page: number;
  pageSize: number;
  onPage: (page: number) => void;
  noun?: string;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const current = Math.min(page, pages);
  return (
    <div className="table-footer">
      <span aria-live="polite">
        {total === 0
          ? `0 ${noun}`
          : `${(current - 1) * pageSize + 1}–${Math.min(current * pageSize, total)} of ${total} ${noun}`}
      </span>
      {pages > 1 && (
        <div className="pagination">
          <Button
            variant="outline"
            size="sm"
            disabled={current === 1}
            onClick={() => onPage(current - 1)}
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
            onClick={() => onPage(current + 1)}
            aria-label="Next page"
          >
            <ChevronRight size={15} />
          </Button>
        </div>
      )}
    </div>
  );
}
