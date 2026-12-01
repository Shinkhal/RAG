import { useEffect, useMemo, useState } from "react";
import { Alert, Button, Form, Input, Modal, Popconfirm, Slider, Switch, Table, Tag, Tooltip, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Bot, Download, Lock, Plus, RefreshCw, Search, Sparkles } from "lucide-react";
import { api, type Persona } from "../api";

type PersonaValues = {
  persona_id: string;
  name: string;
  description?: string;
  system_prompt: string;
  intensity: number;
  is_active: boolean;
};

function csvCell(value: unknown) {
  const text = value === null || value === undefined ? "" : String(value);
  const safe = /^[=+\-@]/.test(text) ? `'${text}` : text;
  return `"${safe.replaceAll('"', '""')}"`;
}

function exportPersonas(rows: Persona[]) {
  const header = ["persona_id", "name", "description", "system_prompt", "intensity", "is_active", "is_system", "version", "created_at", "updated_at"];
  const body = rows.map((persona) => [
    persona.persona_id,
    persona.name,
    persona.description,
    persona.style_config.system_prompt,
    persona.intensity,
    persona.is_active,
    persona.is_system,
    persona.version,
    persona.created_at,
    persona.updated_at,
  ].map(csvCell).join(","));
  const blob = new Blob([[header.join(","), ...body].join("\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `personas-${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function PersonasPage() {
  const [rows, setRows] = useState<Persona[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Persona | null | undefined>(undefined);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm<PersonaValues>();
  const [msg, contextHolder] = message.useMessage();

  async function load() {
    setLoading(true);
    try { setRows(await api.personas()); setError(""); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load personas."); }
    finally { setLoading(false); }
  }

  useEffect(() => { void load(); }, []);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((persona) => [persona.name, persona.persona_id, persona.description || ""]
      .some((value) => value.toLowerCase().includes(needle)));
  }, [rows, query]);

  function openCreate() {
    form.setFieldsValue({ persona_id: "", name: "", description: "", system_prompt: "", intensity: 0.7, is_active: true });
    setEditing(null);
  }
  function openEdit(persona: Persona) {
    form.setFieldsValue({
      persona_id: persona.persona_id,
      name: persona.name,
      description: persona.description || "",
      system_prompt: persona.style_config.system_prompt || "",
      intensity: persona.intensity,
      is_active: persona.is_active,
    });
    setEditing(persona);
  }

  async function save() {
    const values = await form.validateFields();
    setSaving(true);
    const payload = {
      persona_id: values.persona_id.trim().toLowerCase().replace(/\s+/g, "-"),
      name: values.name,
      description: values.description || null,
      style_config: { system_prompt: values.system_prompt },
      intensity: values.intensity,
      is_active: values.is_active,
      version: editing ? editing.version + 1 : 1,
    };
    try {
      if (editing) await api.updatePersona(editing.persona_id, payload);
      else await api.createPersona(payload);
      msg.success(editing ? "Persona updated" : "Persona created");
      setEditing(undefined);
      await load();
    } catch (reason) { msg.error(reason instanceof Error ? reason.message : "Could not save persona"); }
    finally { setSaving(false); }
  }

  async function remove(persona: Persona) {
    try { await api.deletePersona(persona.persona_id); msg.success("Persona deleted"); await load(); }
    catch (reason) { msg.error(reason instanceof Error ? reason.message : "Could not delete persona"); }
  }

  function duplicate(persona: Persona) {
    form.setFieldsValue({
      persona_id: `${persona.persona_id}-copy`,
      name: `${persona.name} (copy)`,
      description: persona.description || "",
      system_prompt: persona.style_config.system_prompt || "",
      intensity: persona.intensity,
      is_active: false,
    });
    setEditing(null);
  }

  const columns: ColumnsType<Persona> = [
    { title: "PERSONA", key: "persona", sorter: (a, b) => a.name.localeCompare(b.name), render: (_, persona) => <div className="persona-cell"><div className="persona-icon"><Bot size={18} /></div><div><strong>{persona.name}</strong><span>{persona.persona_id}{persona.is_system ? " · SYSTEM" : ""}</span></div></div> },
    { title: "DESCRIPTION", dataIndex: "description", render: (description: string | null) => <span className="description-cell">{description || "—"}</span> },
    { title: "INTENSITY", dataIndex: "intensity", sorter: (a, b) => a.intensity - b.intensity, render: (value: number) => <div className="intensity-cell"><div className="intensity-track"><i style={{ width: `${Math.round(value * 100)}%` }} /></div><span>{value.toFixed(1)}</span></div> },
    { title: "VERSION", dataIndex: "version", sorter: (a, b) => a.version - b.version, render: (version: number) => <span className="version-label">v{version}</span> },
    { title: "STATUS", dataIndex: "is_active", filters: [{ text: "Active", value: true }, { text: "Inactive", value: false }], onFilter: (value, persona) => persona.is_active === value, render: (active: boolean) => <Tag className={active ? "state-tag state-active" : "state-tag state-inactive"}><span className="status-dot" />{active ? "ACTIVE" : "INACTIVE"}</Tag> },
    { title: "ACTIONS", key: "actions", align: "right", render: (_, persona) => <div className="persona-actions">
      <Button type="link" onClick={() => openEdit(persona)}>Edit</Button>
      <Button type="link" onClick={() => duplicate(persona)}>Duplicate</Button>
      {persona.is_system
        ? <Tooltip title="Built-in personas can’t be deleted"><Button type="link" disabled icon={<Lock size={12} />}>Locked</Button></Tooltip>
        : <Popconfirm title="Delete this persona?" description="Users will no longer be able to select it." onConfirm={() => void remove(persona)} okText="Delete" okButtonProps={{ danger: true }}><Button type="link" danger>Delete</Button></Popconfirm>}
    </div> },
  ];

  return <div className="page-wrap">
    {contextHolder}
    <div className="page-heading"><div><div className="eyebrow">CONFIGURATION <span className="eyebrow-divider">/</span> AI PERSONALITIES</div><Typography.Title level={2}>Personas</Typography.Title><Typography.Paragraph>Shape the tone and style of responses across your workspace.</Typography.Paragraph></div><Button type="primary" icon={<Plus size={16} />} onClick={openCreate}>New persona</Button></div>
    {error && <Alert type="error" showIcon message={error} />}
    <div className="persona-note"><Sparkles size={16} /><span>Persona changes take effect immediately and clear the active response cache.</span></div>
    <div className="table-toolbar"><div><div className="eyebrow">PERSONA LIBRARY</div><div className="toolbar-caption">{visible.length} of {rows.length} configured personalities</div></div>
      <div className="toolbar-actions">
        <Input allowClear prefix={<Search size={15} />} placeholder="Search personas" value={query} onChange={(event) => setQuery(event.target.value)} className="user-search" />
        <Tooltip title="Refresh library"><Button icon={<RefreshCw size={15} />} onClick={() => void load()} loading={loading} aria-label="Refresh personas" /></Tooltip>
        <Button icon={<Download size={15} />} onClick={() => { exportPersonas(visible); msg.success("Persona export downloaded"); }}>Export CSV</Button>
        <Tag className="count-tag">{rows.filter((persona) => persona.is_active).length} ACTIVE</Tag>
      </div>
    </div>
    <div className="table-frame"><Table rowKey="persona_id" columns={columns} dataSource={visible} loading={loading} pagination={{ pageSize: 10, showSizeChanger: false, showTotal: (count) => `${count} personas` }} locale={{ emptyText: <div className="table-empty">{query ? "No personas match your search." : "No personas have been added."}</div> }} scroll={{ x: 1020 }} /></div>
    <Modal title={<div className="modal-title"><span className="persona-icon"><Bot size={18} /></span><div>{editing === null ? "Create persona" : "Edit persona"}<small>Configure response behavior</small></div></div>} open={editing !== undefined} onCancel={() => setEditing(undefined)} onOk={() => void save()} okText={editing ? "Save changes" : "Create persona"} confirmLoading={saving} forceRender className="persona-modal">
      <Form form={form} layout="vertical" initialValues={{ intensity: 0.7, is_active: true }}>
        <div className="form-two-col"><Form.Item name="persona_id" label="Persona ID" rules={[{ required: true, min: 2, max: 64 }]}><Input disabled={Boolean(editing)} placeholder="e.g. concise-guide" /></Form.Item><Form.Item name="name" label="Display name" rules={[{ required: true, min: 2, max: 120 }]}><Input placeholder="Concise Guide" /></Form.Item></div>
        <Form.Item name="description" label="Short description"><Input placeholder="A clear, direct assistant for everyday questions" /></Form.Item>
        <Form.Item name="system_prompt" label="System prompt" rules={[{ required: true, min: 20, message: "Add at least 20 characters describing the persona style." }]}><Input.TextArea rows={6} placeholder="Describe how this persona should respond..." /></Form.Item>
        <Form.Item name="intensity" label="Style intensity"><Slider min={0} max={1} step={0.1} marks={{ 0: "Subtle", 0.5: "Balanced", 1: "Strong" }} /></Form.Item>
        <Form.Item name="is_active" label="Available to users" valuePropName="checked"><Switch checkedChildren="Active" unCheckedChildren="Inactive" /></Form.Item>
      </Form>
    </Modal>
  </div>;
}
