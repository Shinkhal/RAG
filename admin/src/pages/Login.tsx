import { useState, type FormEvent } from "react";
import { Alert, Button, Card, Form, Input, Typography } from "antd";
import { LockKeyhole, Sparkles } from "lucide-react";
import { useNavigate } from "react-router";
import { api } from "../api";

export function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    setIsPending(true);
    setError("");
    api.login(email, password).then(() => navigate("/admin", { replace: true })).catch((reason) => setError(reason.message || "Sign in failed")).finally(() => setIsPending(false));
  }

  return (
    <main className="login-shell">
      <Card className="login-card" variant="borderless">
        <div className="brand-lockup"><div className="brand-mark"><Sparkles size={21} /></div><div><div className="brand-name">RAG <span>ADMIN</span></div><div className="brand-caption">SYSTEM CONTROL</div></div></div>
        <div className="login-intro"><div className="eyebrow"><LockKeyhole size={13} /> SECURE ACCESS</div><Typography.Title level={2}>Welcome back</Typography.Title><Typography.Paragraph>Sign in with your administrator credentials to continue.</Typography.Paragraph></div>
        {error && <Alert type="error" showIcon message={error} />}
        <Form layout="vertical" onSubmitCapture={submit} className="admin-form">
          <Form.Item label="Email address"><Input autoComplete="username" size="large" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="admin@example.com" /></Form.Item>
          <Form.Item label="Password"><Input.Password autoComplete="current-password" size="large" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Enter your password" /></Form.Item>
          <Button type="primary" htmlType="submit" size="large" block loading={isPending}>Sign in securely</Button>
        </Form>
        <div className="login-footnote">Admin access is separate from your RAG user account.</div>
      </Card>
      <div className="login-side"><div className="side-glow" /><div className="side-content"><div className="side-kicker">YOUR KNOWLEDGE PLATFORM</div><h1>Everything<br />in focus.</h1><p>Monitor usage, manage members, and keep your RAG workspace running smoothly.</p><div className="side-meta"><span className="status-dot" /> PRIVATE ADMIN CONSOLE</div></div><div className="side-index">01 <span>/</span> 04</div></div>
    </main>
  );
}
