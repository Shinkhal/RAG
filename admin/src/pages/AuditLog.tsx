import { useCallback, useEffect, useState } from "react";
import { Alert, App as AntApp, Button, Drawer, Input, Select, Table, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Download, History, RefreshCw, Search } from "lucide-react";
import { api, type AuditEntry } from "../api";

const ACTIONS = [
  { value: "admin.login", label: "Admin login" },
  { value: "admin.logout", label: "Admin logout" },
  { value: "user.update", label: "User updated" },
  { value: "user.revoke_sessions", label: "Sessions revoked" },
  { value: "persona.create", label: "Persona created" },
  { value: "persona.update", label: "Persona updated" },
  { value: "persona.delete", label: "Persona deleted" },
  { value: "settings.feature.update", label: "Feature flag changed" },
  { value: "settings.feature.reset", label: "Feature flag reset" },
];

function tone(action: string) {
  if (action.endsWith(".delete") || action.includes("revoke")) return "danger";
  if (action.includes("login") || action.includes("logout")) return "neutral";
  if (action.endsWith(".create")) return "success";
  return "info";
}

function when(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function payload(value: Record<string, unknown> | null) {
  return value && Object.keys(value).length ? JSON.stringify(value, null, 2) : "—";
}

export function AuditLogPage() {
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [query, setQuery] = useState("");
  const [input, setInput] = useState("");
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<AuditEntry | null>(null);
  const { message } = AntApp.useApp();

  const load = useCallback(async (current: number, search: string, filter: string) => {
    setLoading(true);
    setError("");
    try {
      const result = await api.auditLogs(current, 50, search, filter);
      setRows(result.data);
      setTotal(result.total);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load audit log.");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => { setPage(1); setQuery(input); }, 300);
    return () => window.clearTimeout(timer);
  }, [input]);

  useEffect(() => { void load(page, query, action); }, [load, page, query, action]);

  async function exportCsv() {
    setExporting(true);
    try {
      await api.download(`/audit-logs/export?q=${encodeURIComponent(query)}&action=${encodeURIComponent(action)}`);
      message.success("Audit log export downloaded");
    } catch (reason) { message.error(reason instanceof Error ? reason.message : "Could not export audit log"); }
    finally { setExporting(false); }
  }

  const columns: ColumnsType<AuditEntry> = [
    { title: "WHEN", dataIndex: "created_at", width: 180, render: (value: string) => <span className="audit-time">{when(value)}</span> },
    { title: "ACTION", dataIndex: "action", width: 190, render: (value: string) => <Tag className={`audit-tag audit-${tone(value)}`}>{value}</Tag> },
    { title: "ADMIN", key: "admin", width: 220, render: (_, entry) => <div className="audit-admin"><strong>{entry.admin_email || "system"}</strong><span>{entry.admin_id || "—"}</span></div> },
    { title: "RESOURCE", key: "resource", render: (_, entry) => <div className="audit-resource"><span>{entry.resource_type}</span><code>{entry.resource_id || "—"}</code></div> },
    { title: "IP", dataIndex: "ip", width: 140, render: (value: string | null) => <span className="audit-ip">{value || "—"}</span> },
    { title: "", key: "open", align: "right", width: 90, render: (_, entry) => <Button type="link" onClick={() => setSelected(entry)}>Details</Button> },
  ];

  return <div className="page-wrap">
    <div className="page-heading"><div><div className="eyebrow">SECURITY <span className="eyebrow-divider">/</span> ACTIVITY TRAIL</div><Typography.Title level={2}>Audit log</Typography.Title><Typography.Paragraph>Every administrative action, recorded with actor, target and timestamp.</Typography.Paragraph></div><Tag className="count-tag"><History size={14} /> {total} EVENTS</Tag></div>
    {error && <Alert type="error" showIcon message={error} />}
    <div className="table-toolbar"><div><div className="eyebrow">EVENT HISTORY</div><div className="toolbar-caption">Append-only record of privileged changes</div></div>
      <div className="toolbar-actions">
        <Input allowClear prefix={<Search size={15} />} placeholder="Search action or resource" value={input} onChange={(event) => setInput(event.target.value)} className="user-search" />
        <Select allowClear placeholder="All actions" value={action || undefined} onChange={(value) => { setPage(1); setAction(value || ""); }} options={ACTIONS} className="action-filter" />
        <Tooltip title="Refresh log"><Button icon={<RefreshCw size={15} />} onClick={() => void load(page, query, action)} loading={loading} aria-label="Refresh audit log" /></Tooltip>
        <Button icon={<Download size={15} />} onClick={() => void exportCsv()} loading={exporting}>Export CSV</Button>
      </div>
    </div>
    <div className="table-frame"><Table rowKey="id" columns={columns} dataSource={rows} loading={loading} pagination={{ current: page, pageSize: 50, total, showSizeChanger: false, onChange: setPage, showTotal: (count, range) => `${range[0]}–${range[1]} of ${count}` }} locale={{ emptyText: <div className="table-empty">No audit events match your filters.</div> }} scroll={{ x: 960 }} /></div>
    <Drawer title="Audit event" open={Boolean(selected)} onClose={() => setSelected(null)} width={520} className="audit-drawer">
      {selected && <>
        <div className="audit-detail-head"><Tag className={`audit-tag audit-${tone(selected.action)}`}>{selected.action}</Tag><span className="audit-time">{when(selected.created_at)}</span></div>
        <dl className="audit-detail">
          <div><dt>Event ID</dt><dd><code>{selected.id}</code></dd></div>
          <div><dt>Administrator</dt><dd>{selected.admin_email || "system"}<br /><code>{selected.admin_id || "—"}</code></dd></div>
          <div><dt>Resource</dt><dd>{selected.resource_type}<br /><code>{selected.resource_id || "—"}</code></dd></div>
          <div><dt>Source IP</dt><dd>{selected.ip || "—"}</dd></div>
        </dl>
        <div className="audit-json-block"><div className="eyebrow">BEFORE</div><pre>{payload(selected.before)}</pre></div>
        <div className="audit-json-block"><div className="eyebrow">AFTER</div><pre>{payload(selected.after)}</pre></div>
      </>}
    </Drawer>
  </div>;
}
