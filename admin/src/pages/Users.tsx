import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, App as AntApp, Button, Input, Space, Switch, Table, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Download, KeyRound, RefreshCw, Search, UsersRound } from "lucide-react";
import { api, type AdminUser } from "../api";

function date(value: string | null) {
  return value ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value)) : "Never";
}

export function UsersPage() {
  const [rows, setRows] = useState<AdminUser[]>([]);
  const [query, setQuery] = useState("");
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [workingId, setWorkingId] = useState("");
  const { message, modal } = AntApp.useApp();
  const searchTimer = useRef<number | undefined>(undefined);

  const load = useCallback(async (page: number, search: string) => {
    setLoading(true);
    setError("");
    try {
      const result = await api.users(page, search);
      setRows(result.data);
      setTotal(result.total);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load users.");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(currentPage, query); }, [load, currentPage, query]);

  function search(value: string) {
    setInput(value);
    window.clearTimeout(searchTimer.current);
    searchTimer.current = window.setTimeout(() => { setCurrentPage(1); setQuery(value); }, 300);
  }

  async function exportCsv() {
    setExporting(true);
    try { await api.download(`/users/export?q=${encodeURIComponent(query)}`); message.success("User export downloaded"); }
    catch (reason) { message.error(reason instanceof Error ? reason.message : "Could not export users"); }
    finally { setExporting(false); }
  }

  async function toggle(user: AdminUser, active: boolean) {
    setWorkingId(user.id);
    try {
      await api.updateUser(user.id, active);
      setRows((current) => current.map((item) => item.id === user.id ? { ...item, is_active: active } : item));
      message.success(active ? "Account activated" : "Account suspended");
    } catch (reason) { message.error(reason instanceof Error ? reason.message : "Could not update account"); }
    finally { setWorkingId(""); }
  }

  function revoke(user: AdminUser) {
    modal.confirm({
      title: "Revoke all active sessions?",
      content: `This will sign ${user.first_name} ${user.last_name} out of every device.`,
      okText: "Revoke sessions", okButtonProps: { danger: true },
      async onOk() {
        setWorkingId(user.id);
        try { await api.revokeSessions(user.id); message.success("Active sessions revoked"); }
        catch (reason) { message.error(reason instanceof Error ? reason.message : "Could not revoke sessions"); }
        finally { setWorkingId(""); }
      },
    });
  }

  const columns: ColumnsType<AdminUser> = useMemo(() => [
    { title: "MEMBER", key: "member", sorter: (a, b) => `${a.first_name} ${a.last_name}`.localeCompare(`${b.first_name} ${b.last_name}`), render: (_, user) => <div className="user-cell"><div className="user-avatar">{user.first_name.slice(0, 1)}{user.last_name.slice(0, 1)}</div><div><strong>{user.first_name} {user.last_name}</strong><span>{user.email}</span></div></div> },
    { title: "STATUS", dataIndex: "is_active", filters: [{ text: "Active", value: true }, { text: "Suspended", value: false }], onFilter: (value, user) => user.is_active === value, render: (active: boolean) => <Tag className={active ? "state-tag state-active" : "state-tag state-inactive"}><span className="status-dot" />{active ? "ACTIVE" : "SUSPENDED"}</Tag> },
    { title: "DOCUMENTS", dataIndex: "documents", align: "center", sorter: (a, b) => a.documents - b.documents },
    { title: "SESSIONS", dataIndex: "sessions", align: "center", sorter: (a, b) => a.sessions - b.sessions },
    { title: "QUERIES", dataIndex: "queries", align: "center", sorter: (a, b) => a.queries - b.queries },
    { title: "LAST SIGN IN", dataIndex: "last_login_at", sorter: (a, b) => (a.last_login_at || "").localeCompare(b.last_login_at || ""), render: date },
    { title: "JOINED", dataIndex: "created_at", sorter: (a, b) => a.created_at.localeCompare(b.created_at), render: date },
    { title: "ACTIONS", key: "actions", align: "right", render: (_, user) => <Space size={12}><Switch size="small" checked={user.is_active} loading={workingId === user.id} onChange={(checked) => void toggle(user, checked)} aria-label={`${user.is_active ? "Suspend" : "Activate"} ${user.email}`} /><Tooltip title="Revoke all sessions"><Button type="text" className="row-action" icon={<KeyRound size={15} />} onClick={() => revoke(user)} aria-label={`Revoke sessions for ${user.email}`} /></Tooltip></Space> },
  ], [workingId]);

  return <div className="page-wrap">
    <div className="page-heading"><div><div className="eyebrow">DIRECTORY <span className="eyebrow-divider">/</span> MEMBERS</div><Typography.Title level={2}>Users</Typography.Title><Typography.Paragraph>Review accounts and manage access to your workspace.</Typography.Paragraph></div><Tag className="count-tag"><UsersRound size={14} /> {total} MEMBERS</Tag></div>
    {error && <Alert type="error" showIcon message={error} />}
    <div className="table-toolbar"><div><div className="eyebrow">USER DIRECTORY</div><div className="toolbar-caption">Search and manage registered accounts</div></div>
      <div className="toolbar-actions">
        <Input allowClear prefix={<Search size={15} />} placeholder="Search by name or email" value={input} onChange={(event) => search(event.target.value)} className="user-search" />
        <Tooltip title="Refresh list"><Button icon={<RefreshCw size={15} />} onClick={() => void load(currentPage, query)} loading={loading} aria-label="Refresh users" /></Tooltip>
        <Button icon={<Download size={15} />} onClick={() => void exportCsv()} loading={exporting}>Export CSV</Button>
      </div>
    </div>
    <div className="table-frame"><Table rowKey="id" columns={columns} dataSource={rows} loading={loading} pagination={{ current: currentPage, pageSize: 20, total, showSizeChanger: false, onChange: setCurrentPage, showTotal: (count, range) => `${range[0]}–${range[1]} of ${count}` }} locale={{ emptyText: <div className="table-empty">No matching users found.</div> }} scroll={{ x: 980 }} /></div>
  </div>;
}
