import { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, App as AntApp, Button, Skeleton, Switch, Tag, Tooltip, Typography } from "antd";
import { RotateCcw, Settings2, SlidersHorizontal } from "lucide-react";
import { api, type FeatureFlagSetting } from "../api";

const CATEGORY_LABELS: Record<string, { title: string; caption: string }> = {
  retrieval: { title: "Retrieval & answering", caption: "Applied to every chat query" },
  ingestion: { title: "Document ingestion", caption: "Applied when documents are processed" },
};

function stateLabel(value: boolean) {
  return value ? "ON" : "OFF";
}

export function SettingsPage() {
  const [flags, setFlags] = useState<FeatureFlagSetting[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState<string[]>([]);
  const { message } = AntApp.useApp();

  const load = useCallback(async () => {
    setLoading(true);
    try { setFlags(await api.featureFlags()); setError(""); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load runtime settings."); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const groups = useMemo(() => {
    const result = new Map<string, FeatureFlagSetting[]>();
    flags.forEach((flag) => result.set(flag.category, [...(result.get(flag.category) || []), flag]));
    return [...result.entries()];
  }, [flags]);

  const overridden = flags.filter((flag) => flag.source === "override");

  function mark(key: string, active: boolean) {
    setSaving((current) => active ? [...current, key] : current.filter((item) => item !== key));
  }

  async function toggle(flag: FeatureFlagSetting, enabled: boolean) {
    mark(flag.key, true);
    setFlags((current) => current.map((item) => item.key === flag.key ? { ...item, value: enabled, source: "override" } : item));
    try {
      setFlags(await api.updateFeatureFlags({ [flag.key]: enabled }));
      message.success(`${flag.label} is now ${stateLabel(enabled)}`);
    } catch (reason) {
      setFlags((current) => current.map((item) => item.key === flag.key ? flag : item));
      message.error(reason instanceof Error ? reason.message : "Could not update setting");
    } finally { mark(flag.key, false); }
  }

  async function reset(flag: FeatureFlagSetting) {
    const snapshot = flags;
    mark(flag.key, true);
    setFlags((current) => current.map((item) => item.key === flag.key
      ? { ...item, value: item.env_default, source: "env" as const, updated_at: null }
      : item));
    try {
      await api.resetFeatureFlag(flag.key);
      message.success(`${flag.label} restored to its environment default`);
      try { setFlags(await api.featureFlags()); } catch { /* keep the optimistic state */ }
    } catch (reason) {
      setFlags(snapshot);
      message.error(reason instanceof Error ? reason.message : "Could not reset setting");
    } finally { mark(flag.key, false); }
  }

  async function resetAll() {
    const snapshot = flags;
    const keys = overridden.map((flag) => flag.key);
    if (!keys.length) return;
    keys.forEach((key) => mark(key, true));
    setFlags((current) => current.map((item) => keys.includes(item.key)
      ? { ...item, value: item.env_default, source: "env" as const, updated_at: null }
      : item));
    try {
      await Promise.all(keys.map((key) => api.resetFeatureFlag(key)));
      message.success("All flags restored to environment defaults");
      try { setFlags(await api.featureFlags()); } catch { /* keep the optimistic state */ }
    } catch (reason) {
      try { setFlags(await api.featureFlags()); } catch { setFlags(snapshot); }
      message.error(reason instanceof Error ? reason.message : "Could not reset settings");
    } finally { keys.forEach((key) => mark(key, false)); }
  }

  return <div className="page-wrap">
    <div className="page-heading">
      <div><div className="eyebrow">PLATFORM <span className="eyebrow-divider">/</span> RUNTIME CONFIG</div><Typography.Title level={2}>Settings</Typography.Title><Typography.Paragraph>Toggle feature flags without redeploying. Values are stored in the database and applied to new requests.</Typography.Paragraph></div>
      <div className="settings-heading-actions">
        {overridden.length > 0 && <Button icon={<RotateCcw size={15} />} onClick={() => void resetAll()}>Reset all</Button>}
        <Tag className="count-tag"><SlidersHorizontal size={14} /> {flags.length} FLAGS</Tag>
      </div>
    </div>
    {error && <Alert type="error" showIcon message={error} />}
    <div className="settings-note">
      <Settings2 size={16} />
      <span>Environment variables remain the fallback. Changes reach every instance within about 10 seconds; a reset restores the env value.</span>
    </div>
    {loading ? <div className="settings-groups"><Skeleton active paragraph={{ rows: 6 }} /></div> : <div className="settings-groups">
      {groups.map(([category, items]) => <section key={category} className="settings-group">
        <div className="settings-group-head">
          <div><div className="eyebrow">{CATEGORY_LABELS[category]?.title || category}</div><span>{CATEGORY_LABELS[category]?.caption || ""}</span></div>
          <Tag className="count-tag">{items.filter((item) => item.value).length}/{items.length} ON</Tag>
        </div>
        <div className="settings-card">
          {items.map((flag) => <div key={flag.key} className={`setting-row ${flag.value ? "setting-on" : ""}`}>
            <div className="setting-info">
              <div className="setting-title">
                <strong>{flag.label}</strong>
                {flag.source === "override" && <span className="setting-badge">OVERRIDE</span>}
              </div>
              <p>{flag.description}</p>
              <div className="setting-meta">
                <code>{flag.env_var}</code>
                <span>Env default: <b>{stateLabel(flag.env_default)}</b></span>
                {flag.source === "override" && flag.updated_at && <span>Updated {new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(flag.updated_at))}</span>}
              </div>
            </div>
            <div className="setting-control">
              {flag.source === "override" && <Tooltip title="Restore environment default"><Button type="text" className="setting-reset" icon={<RotateCcw size={14} />} onClick={() => void reset(flag)} loading={saving.includes(flag.key)} aria-label={`Reset ${flag.label}`} /></Tooltip>}
              <span className={`setting-state ${flag.value ? "setting-state-on" : ""}`}>{stateLabel(flag.value)}</span>
              <Switch checked={flag.value} loading={saving.includes(flag.key)} onChange={(checked) => void toggle(flag, checked)} aria-label={`Toggle ${flag.label}`} />
            </div>
          </div>)}
        </div>
      </section>)}
      <p className="settings-footnote">Infrastructure settings such as database URLs, Redis, SMTP credentials, logging and proxy trust still require environment variables and a restart.</p>
    </div>}
  </div>;
}
