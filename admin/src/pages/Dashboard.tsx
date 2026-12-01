import { useEffect, useState } from "react";
import {
  Alert,
  Card,
  Col,
  Empty,
  Row,
  Segmented,
  Skeleton,
  Tag,
  Tooltip as AntTooltip,
  Typography,
} from "antd";
import {
  Area,
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, ArrowUpRight, Clock3, Database, FileStack, Gauge, Layers3, Users } from "lucide-react";
import { api, type Analytics, type Overview } from "../api";

const metrics = [
  { key: "users", label: "Total accounts", icon: Users, detail: "registered members", tone: "mint" },
  { key: "active_users_7d", label: "Active this week", icon: Activity, detail: "logged in · 7 days", tone: "blue" },
  { key: "documents", label: "Documents", icon: FileStack, detail: "across all workspaces", tone: "amber" },
  { key: "queries_24h", label: "Queries · 24h", icon: Gauge, detail: "answered requests", tone: "violet" },
] as const;

const RANGES = [7, 30, 90] as const;
const CACHE_COLORS = ["#1c6b55", "#d8a44a"];
const CHART_GREEN = "#1c6b55";
const CHART_AMBER = "#c99a3f";
const CHART_BLUE = "#4a7d96";

function number(value: number) {
  return new Intl.NumberFormat("en-US").format(value);
}

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning." : hour < 18 ? "Good afternoon." : "Good evening.";
}

function shortDate(value: string) {
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" }).format(new Date(`${value}T00:00:00`));
}

function ChartTip({ active, payload, label }: { active?: boolean; payload?: Array<{ name?: string; value?: number; color?: string }>; label?: string }) {
  if (!active || !payload?.length) return null;
  return <div className="chart-tip">
    <span className="chart-tip-label">{label}</span>
    {payload.map((item) => <div key={item.name} className="chart-tip-row"><i style={{ background: item.color }} />{item.name}<b>{number(Number(item.value ?? 0))}</b></div>)}
  </div>;
}

export function DashboardPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [range, setRange] = useState<number>(30);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [refreshedAt, setRefreshedAt] = useState<Date | null>(null);

  useEffect(() => {
    api.overview()
      .then((result) => { setData(result); setRefreshedAt(new Date()); })
      .catch((reason) => setError(reason.message || "Could not load dashboard."))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    let active = true;
    setAnalyticsLoading(true);
    api.analytics(range)
      .then((result) => { if (active) setAnalytics(result); })
      .catch((reason) => { if (active) setError(reason.message || "Could not load analytics."); })
      .finally(() => { if (active) setAnalyticsLoading(false); });
    return () => { active = false; };
  }, [range]);

  const activity = (analytics?.queries || []).map((point, index) => ({
    date: shortDate(point.date),
    Queries: point.count,
    Documents: analytics?.documents[index]?.count ?? 0,
    Signups: analytics?.signups[index]?.count ?? 0,
  }));
  const latency = (analytics?.latency || []).map((point) => ({ date: shortDate(point.date), Latency: point.value || null }));
  const cacheEntries = Object.entries(analytics?.query_cache || {}).map(([name, value]) => ({ name: name === "cached" ? "Cache hit" : "Fresh", value }));
  const cacheTotal = cacheEntries.reduce((total, entry) => total + entry.value, 0);
  const personaUsage = (analytics?.persona_usage || []).slice(0, 7);
  const personaMax = Math.max(...personaUsage.map((entry) => entry.count), 1);
  const hasActivity = activity.some((point) => point.Queries || point.Documents || point.Signups);
  const hasLatency = latency.some((point) => point.Latency);
  const rangeLabel = `LAST ${range} DAYS`;

  return <div className="page-wrap">
    <div className="page-heading"><div><div className="eyebrow">OVERVIEW <span className="eyebrow-divider">/</span> PLATFORM HEALTH</div><Typography.Title level={2}>{greeting()}</Typography.Title><Typography.Paragraph>Here’s what’s happening across your RAG workspace.</Typography.Paragraph></div><Tag className="live-tag"><span className="status-dot" /> LIVE OVERVIEW</Tag></div>
    {error && <Alert type="error" showIcon message={error} closable onClose={() => setError("")} />}
    <div className="section-title"><span>KEY METRICS</span><span className="subtle">All time unless noted</span></div>
    <Row gutter={[16, 16]} className="metric-row">
      {metrics.map((metric, index) => {
        const Icon = metric.icon;
        const value = data?.[metric.key] ?? 0;
        return <Col xs={24} sm={12} xl={6} key={metric.key}><Card className={`metric-card tone-${metric.tone}`} variant="borderless" style={{ animationDelay: `${index * 70}ms` }}>
          {loading ? <Skeleton active paragraph={{ rows: 1 }} /> : <><div className="metric-top"><span className="metric-icon"><Icon size={18} /></span><span className="metric-arrow"><ArrowUpRight size={15} /></span></div><div className="metric-value">{number(value)}</div><div className="metric-label">{metric.label}</div><div className="metric-detail">{metric.detail}</div></>}
        </Card></Col>;
      })}
    </Row>

    <div className="section-title analytics-title"><span>ANALYTICS</span><Segmented size="small" value={range} onChange={(value) => setRange(Number(value))} options={RANGES.map((days) => ({ label: `${days}D`, value: days }))} /></div>
    <Row gutter={[16, 16]} className="chart-row">
      <Col xs={24} xl={16}><Card className="panel-card chart-panel" variant="borderless">
        <div className="panel-heading"><div><div className="eyebrow">USAGE TRENDS</div><h3>Queries &amp; documents</h3></div><Tag className="period-tag">{rangeLabel}</Tag></div>
        {analyticsLoading ? <Skeleton active paragraph={{ rows: 6 }} /> : hasActivity ? <div className="chart-canvas">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={activity} margin={{ top: 8, right: 6, bottom: 0, left: -22 }}>
              <defs><linearGradient id="queryFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={CHART_GREEN} stopOpacity={0.28} /><stop offset="100%" stopColor={CHART_GREEN} stopOpacity={0.02} /></linearGradient></defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#eef2ef" />
              <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#8a9790" }} tickLine={false} axisLine={{ stroke: "#e8ede9" }} minTickGap={22} />
              <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#8a9790" }} tickLine={false} axisLine={false} width={44} />
              <Tooltip content={<ChartTip />} cursor={{ stroke: "#cfdad3", strokeDasharray: "3 3" }} />
              <Legend iconType="circle" iconSize={7} wrapperStyle={{ fontSize: 11, color: "#65736c", paddingTop: 8 }} />
              <Area type="monotone" dataKey="Queries" stroke={CHART_GREEN} strokeWidth={2} fill="url(#queryFill)" isAnimationActive={false} />
              <Bar dataKey="Documents" fill={CHART_AMBER} barSize={10} radius={[3, 3, 0, 0]} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div> : <div className="chart-canvas chart-empty"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={`No activity in the last ${range} days`} /></div>}
      </Card></Col>
      <Col xs={24} xl={8}><Card className="panel-card chart-panel" variant="borderless">
        <div className="panel-heading"><div><div className="eyebrow">RESPONSE CACHE</div><h3>Hit rate</h3></div><Tag className="period-tag">{rangeLabel}</Tag></div>
        {analyticsLoading ? <Skeleton active paragraph={{ rows: 5 }} /> : cacheTotal ? <>
          <div className="donut-wrap">
            <ResponsiveContainer width={170} height={170}>
              <PieChart>
                <Pie data={cacheEntries} dataKey="value" nameKey="name" innerRadius={52} outerRadius={74} paddingAngle={3} stroke="none" isAnimationActive={false}>
                  {cacheEntries.map((entry, index) => <Cell key={entry.name} fill={CACHE_COLORS[index % CACHE_COLORS.length]} />)}
                </Pie>
                <Tooltip content={<ChartTip />} />
              </PieChart>
            </ResponsiveContainer>
            <div className="donut-center"><strong>{Math.round(((analytics?.query_cache.cached || 0) / cacheTotal) * 100)}%</strong><span>cached</span></div>
          </div>
          <div className="legend-list">
            {cacheEntries.map((entry, index) => <div key={entry.name} className="legend-row"><i style={{ background: CACHE_COLORS[index % CACHE_COLORS.length] }} /><span>{entry.name}</span><b>{number(entry.value)}</b><em>{Math.round((entry.value / cacheTotal) * 100)}%</em></div>)}
            <div className="legend-row legend-total"><span>Total queries</span><b>{number(cacheTotal)}</b></div>
          </div>
        </> : <div className="chart-canvas chart-empty"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No queries yet" /></div>}
      </Card></Col>
    </Row>

    <Row gutter={[16, 16]} className="chart-row">
      <Col xs={24} xl={14}><Card className="panel-card chart-panel" variant="borderless">
        <div className="panel-heading"><div><div className="eyebrow">PERFORMANCE</div><h3>Response latency</h3></div><Tag className="period-tag">{rangeLabel}</Tag></div>
        {analyticsLoading ? <Skeleton active paragraph={{ rows: 5 }} /> : hasLatency ? <div className="chart-canvas chart-canvas-sm">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={latency} margin={{ top: 8, right: 10, bottom: 0, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#eef2ef" />
              <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#8a9790" }} tickLine={false} axisLine={{ stroke: "#e8ede9" }} minTickGap={26} />
              <YAxis tick={{ fontSize: 10, fill: "#8a9790" }} tickLine={false} axisLine={false} width={54} tickFormatter={(value: number) => `${Math.round(value)}ms`} />
              <Tooltip content={<ChartTip />} cursor={{ stroke: "#cfdad3", strokeDasharray: "3 3" }} />
              <Line type="monotone" dataKey="Latency" stroke={CHART_BLUE} strokeWidth={2} dot={{ r: 3, fill: CHART_BLUE, strokeWidth: 0 }} activeDot={{ r: 4 }} connectNulls={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div> : <div className="chart-canvas chart-canvas-sm chart-empty"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No latency samples" /></div>}
      </Card></Col>
      <Col xs={24} xl={10}><Card className="panel-card chart-panel" variant="borderless">
        <div className="panel-heading"><div><div className="eyebrow">PERSONAS</div><h3>Most used</h3></div><Tag className="period-tag">{rangeLabel}</Tag></div>
        {analyticsLoading ? <Skeleton active paragraph={{ rows: 5 }} /> : personaUsage.length ? <div className="persona-usage">
          {personaUsage.map((entry) => <div key={entry.persona_id || entry.name} className="usage-row">
            <div className="usage-label"><span>{entry.name}</span><b>{number(entry.count)}</b></div>
            <div className="usage-track"><i style={{ width: `${Math.max((entry.count / personaMax) * 100, 3)}%` }} /></div>
          </div>)}
        </div> : <div className="chart-canvas chart-canvas-sm chart-empty"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No persona usage yet" /></div>}
      </Card></Col>
    </Row>

    <Row gutter={[16, 16]} className="lower-row">
      <Col xs={24} xl={15}><Card className="panel-card activity-panel" variant="borderless">
        <div className="panel-heading"><div><div className="eyebrow">SYSTEM PULSE</div><h3>Workspace activity</h3></div><Tag className="period-tag">LAST 7 DAYS</Tag></div>
        {loading ? <Skeleton active /> : <><div className="activity-big">{number(data?.queries || 0)} <span>total queries</span></div><div className="activity-chart" aria-label="Query activity chart">
          {(data?.query_activity_7d || []).map((item, index, items) => {
            const max = Math.max(...items.map((entry) => entry.count), 1);
            const height = Math.max(item.count ? (item.count / max) * 100 : 5, 5);
            return <div key={item.date} className={`chart-bar ${index === items.length - 1 ? "chart-bar-active" : ""}`} style={{ height: `${height}%` }} title={`${item.date}: ${item.count} queries`} />;
          })}
        </div><div className="chart-labels"><span>{data?.query_activity_7d?.[0]?.date || "7 DAYS AGO"}</span><span>{data?.query_activity_7d?.at(-1)?.date || "NOW"}</span></div></>}
      </Card></Col>
      <Col xs={24} xl={9}><Card className="panel-card health-panel" variant="borderless">
        <div className="panel-heading"><div><div className="eyebrow">OPERATIONS</div><h3>System snapshot</h3></div><Activity size={17} className="panel-muted-icon" /></div>
        <div className="health-list">
          <div className="health-item"><span className="health-icon"><Layers3 size={16} /></span><div className="health-text"><strong>Vector index</strong><span>Indexed knowledge chunks</span></div><b>{loading ? "—" : number(data?.chunks || 0)}</b></div>
          <div className="health-item"><span className="health-icon"><Clock3 size={16} /></span><div className="health-text"><strong>Avg. response</strong><span>7-day query latency</span></div><b>{loading ? "—" : `${Math.round(data?.average_latency_ms_7d || 0)} ms`}</b></div>
          <div className="health-item"><span className="health-icon"><Database size={16} /></span><div className="health-text"><strong>Ingestion queue</strong><span>Waiting or processing</span></div><b>{loading ? "—" : number(data?.ingest_jobs_queued || 0)}</b></div>
          <div className="health-item"><span className="health-icon health-icon-warn"><Activity size={16} /></span><div className="health-text"><strong>Failed jobs</strong><span>Requires attention</span></div><b className={(data?.ingest_jobs_failed || 0) > 0 ? "warning-number" : ""}>{loading ? "—" : number(data?.ingest_jobs_failed || 0)}</b></div>
        </div>
        {!analyticsLoading && analytics && Object.keys(analytics.ingest_status).length > 0 && <div className="status-breakdown">
          <div className="status-breakdown-head">INGESTION STATUS <AntTooltip title="All ingestion jobs by current status"><span className="help-dot">?</span></AntTooltip></div>
          {Object.entries(analytics.ingest_status).map(([status, count]) => <span key={status} className={`status-chip status-${status}`}>{status} <b>{count}</b></span>)}
        </div>}
        <div className="health-foot"><span className="status-dot" /> {refreshedAt ? `Updated ${refreshedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "Connecting…"} <span className="health-lock">SECURE</span></div>
      </Card></Col>
    </Row>
  </div>;
}
