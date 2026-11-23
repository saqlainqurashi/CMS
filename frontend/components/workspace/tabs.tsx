"use client";
import * as Tabs from "@radix-ui/react-tabs";

export type TabDef = {
  id: string;
  label: string;
  count?: number;
  content: React.ReactNode;
};

/** Accessible tab set. Content is passed as already-rendered nodes, so server components can feed it directly. */
export function TabSet({
  tabs,
  label,
  defaultTab,
}: {
  tabs: TabDef[];
  label: string;
  defaultTab?: string;
}) {
  return (
    <Tabs.Root defaultValue={defaultTab ?? tabs[0].id}>
      <Tabs.List className="tabs-list" aria-label={label}>
        {tabs.map((t) => (
          <Tabs.Trigger key={t.id} value={t.id}>
            {t.label}
            {t.count !== undefined && (
              <span className="ws-tab-count">{t.count}</span>
            )}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      {tabs.map((t) => (
        <Tabs.Content key={t.id} value={t.id}>
          {t.content}
        </Tabs.Content>
      ))}
    </Tabs.Root>
  );
}
