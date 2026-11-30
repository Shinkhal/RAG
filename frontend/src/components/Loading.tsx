import type { CSSProperties } from "react";
import { Logo } from "./Logo";

type SpinnerSize = "sm" | "md" | "lg";

const SPINNER_DIMENSIONS: Record<SpinnerSize, number> = { sm: 14, md: 16, lg: 22 };

export function Spinner({ size = "md", label }: { size?: SpinnerSize; label?: string }) {
  const dimension = SPINNER_DIMENSIONS[size];

  return (
    <span
      className={`loader-spinner loader-spinner--${size}`}
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <svg viewBox="0 0 24 24" width={dimension} height={dimension} fill="none" aria-hidden="true">
        <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" opacity=".22" />
        <circle
          cx="12"
          cy="12"
          r="9"
          stroke="currentColor"
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray="46 60"
        />
      </svg>
    </span>
  );
}

export function Skeleton({
  width = "100%",
  height = 12,
  radius = 6,
  circle = false,
  className = "",
  style,
}: {
  width?: number | string;
  height?: number | string;
  radius?: number | string;
  circle?: boolean;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <span
      aria-hidden="true"
      className={`skeleton${circle ? " skeleton--circle" : ""}${className ? ` ${className}` : ""}`}
      style={{ width, height, borderRadius: circle ? "50%" : radius, ...style }}
    />
  );
}

export function SkeletonText({
  lines = 3,
  widths,
}: {
  lines?: number;
  widths?: string[];
}) {
  return (
    <span className="skeleton-text" aria-hidden="true">
      {Array.from({ length: lines }, (_, index) => (
        <span
          key={index}
          className="skeleton skeleton--text"
          style={{
            width: widths?.[index] ?? (index === lines - 1 ? "62%" : "100%"),
          }}
        />
      ))}
    </span>
  );
}

export function LoadingDots({ label }: { label?: string }) {
  return (
    <span
      className="loading-dots"
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <i />
      <i />
      <i />
    </span>
  );
}

export function PageLoader() {
  return (
    <div className="page-loader" role="status" aria-live="polite">
      <span className="page-loader__mark" aria-hidden="true">
        <Logo size="lg" showText={false} />
      </span>
      <span className="page-loader__word" aria-hidden="true">
        RAG Workspace
      </span>
      <span className="visually-hidden">Loading workspace…</span>
    </div>
  );
}

export function ConversationSkeleton() {
  return (
    <div className="conversation-skeleton" role="status" aria-live="polite">
      <div className="conversation-skeleton__question" aria-hidden="true">
        <Skeleton width={78} height={9} />
        <Skeleton width="100%" height={12} />
        <Skeleton width="68%" height={12} />
      </div>
      <div className="conversation-skeleton__answer" aria-hidden="true">
        <div className="conversation-skeleton__heading">
          <Skeleton width={26} height={26} radius={8} />
          <Skeleton width={148} height={11} />
        </div>
        <SkeletonText lines={4} widths={["100%", "94%", "88%", "56%"]} />
        <Skeleton width={126} height={28} radius={8} />
      </div>
      <span className="visually-hidden">Loading conversation…</span>
    </div>
  );
}

export function SidebarSkeleton({ rows = 4 }: { rows?: number }) {
  const widths = ["86%", "70%", "79%", "62%", "74%", "58%"];

  return (
    <div className="sidebar-skeleton" role="status" aria-live="polite">
      {Array.from({ length: rows }, (_, index) => (
        <div className="sidebar-skeleton__row" key={index} aria-hidden="true">
          <Skeleton width={17} height={17} radius={5} />
          <Skeleton width={widths[index % widths.length]} height={11} />
        </div>
      ))}
      <span className="visually-hidden">Loading notebooks…</span>
    </div>
  );
}

export function WorkspaceSkeleton() {
  return (
    <div className="workspace-skeleton" role="status" aria-live="polite">
      <div className="workspace-skeleton__card" aria-hidden="true">
        <Skeleton width={56} height={56} radius={16} />
        <Skeleton width={226} height={18} />
        <Skeleton width={296} height={12} />
        <Skeleton width={236} height={12} />
        <div className="workspace-skeleton__actions">
          <Skeleton width={188} height={40} radius={9} />
          <Skeleton width={188} height={40} radius={9} />
        </div>
      </div>
      <span className="visually-hidden">Loading notebooks…</span>
    </div>
  );
}

export function DocumentListSkeleton({
  rows = 3,
  variant = "list",
}: {
  rows?: number;
  variant?: "list" | "cards";
}) {
  return (
    <div className="document-skeleton" data-variant={variant} role="status" aria-live="polite">
      {Array.from({ length: rows }, (_, index) => (
        <div className="document-skeleton__row" key={index} aria-hidden="true">
          <Skeleton width={19} height={19} radius={5} />
          <div className="document-skeleton__body">
            <Skeleton width={`${86 - index * 9}%`} height={11} />
            <Skeleton width={`${54 - index * 5}%`} height={9} />
          </div>
          <Skeleton width={52} height={18} radius={5} />
        </div>
      ))}
      <span className="visually-hidden">Loading documents…</span>
    </div>
  );
}

export function PreferencesSkeleton() {
  return (
    <div className="preferences-skeleton" role="status" aria-live="polite">
      <div className="preferences-skeleton__grid" aria-hidden="true">
        {[0, 1].map((index) => (
          <div className="preferences-skeleton__field" key={index}>
            <Skeleton width={58} height={10} />
            <Skeleton height={42} radius={8} />
          </div>
        ))}
      </div>
      <div className="preferences-skeleton__toggle" aria-hidden="true">
        <div className="preferences-skeleton__copy">
          <Skeleton width={132} height={11} />
          <Skeleton width={198} height={9} />
        </div>
        <Skeleton width={42} height={24} radius={999} />
      </div>
      <Skeleton width={128} height={38} radius={9} />
      <span className="visually-hidden">Loading preferences…</span>
    </div>
  );
}
