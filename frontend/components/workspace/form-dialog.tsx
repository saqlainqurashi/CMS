"use client";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";

/**
 * Modal form used by every workspace. Fields are uncontrolled and read from FormData on submit; there is no
 * validation in the frontend-only phase — the handler receives whatever was entered.
 */
export function FormDialog({
  open,
  onOpenChange,
  title,
  description,
  submitLabel,
  destructive = false,
  onSubmit,
  children,
  wide,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  submitLabel: string;
  destructive?: boolean;
  onSubmit: (data: FormData) => void;
  children: React.ReactNode;
  wide?: boolean;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      description={description}
      wide={wide}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit(new FormData(e.currentTarget));
          onOpenChange(false);
        }}
      >
        <div className="dialog-body ws-form">{children}</div>
        <div className="dialog-footer">
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            variant={destructive ? "destructive" : "default"}
          >
            {submitLabel}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export const str = (data: FormData, key: string) => String(data.get(key) ?? "");
