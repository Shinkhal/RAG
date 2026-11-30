import { useId, useRef, useState, type FormEvent } from "react";
import { BookOpen, LogOut, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Plus, Sun } from "lucide-react";
import { api, errorMessage, type Account, type Notebook } from "../api";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { SidebarSkeleton, Skeleton, Spinner } from "./Loading";
import { Logo } from "./Logo";
import { applyTheme, storeTheme, type ThemePreference } from "../theme";

const THEME_CYCLE: ThemePreference[] = ["system", "light", "dark"];
const THEME_LABELS: Record<ThemePreference, string> = { system: "System", light: "Light", dark: "Dark" };
const nameOf = (notebook: Notebook) => notebook.title || "Untitled notebook";

function CreateNotebookDialog({ onCreate }: { onCreate: (notebook: Notebook) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const id = useId();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const title = String(new FormData(event.currentTarget).get("title") || "").trim();
    if (!title) {
      setError("Enter a notebook name.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      onCreate(await api.createNotebook(title));
      dialog.current?.close();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return <>
    <Button variant="secondary" size="sm" className="sidebar-new-button" onClick={() => { setError(""); dialog.current?.showModal(); }}><Plus size={15} aria-hidden="true" />New notebook</Button>
    <dialog ref={dialog} aria-labelledby={`${id}-title`} onCancel={event => { if (saving) event.preventDefault(); }}>
      <form onSubmit={submit}>
        <h2 id={`${id}-title`}>New notebook</h2>
        <label htmlFor={`${id}-name`}>Notebook name</label>
        <input id={`${id}-name`} name="title" required maxLength={120} placeholder="e.g. Research notes" />
        {error && <Alert>{error}</Alert>}
        <div className="dialog-actions">
          <Button variant="secondary" disabled={saving} type="button" onClick={() => dialog.current?.close()}>Cancel</Button>
          <Button type="submit" loading={saving}>Create notebook</Button>
        </div>
      </form>
    </dialog>
  </>;
}

export function WorkspaceSidebar({
  account, theme, onThemeChange, notebooks, loading, collapsed, signingOut, currentPage = "workspace",
  selectedId, onToggle, onSelect, onNotebookCreated, onSignOut, onAccountUpdate,
}: {
  account: Account;
  theme: ThemePreference;
  onThemeChange: (theme: ThemePreference) => void;
  notebooks: Notebook[];
  loading: boolean;
  collapsed: boolean;
  signingOut: boolean;
  currentPage?: "workspace" | "profile";
  selectedId?: string;
  onToggle: () => void;
  onSelect: (notebook: Notebook) => void;
  onNotebookCreated: (notebook: Notebook) => void;
  onSignOut: () => void;
  onAccountUpdate: (account: Account) => void;
}) {
  const [savingTheme, setSavingTheme] = useState(false);
  const displayName = account.first_name || account.last_name ? `${account.first_name} ${account.last_name}`.trim() : account.email;
  const initials = `${account.first_name.charAt(0)}${account.last_name.charAt(0)}`.toUpperCase() || account.email.charAt(0).toUpperCase();
  const ThemeIcon = theme === "dark" ? Moon : theme === "light" ? Sun : Monitor;

  async function cycleTheme() {
    if (savingTheme) return;
    const next = THEME_CYCLE[(THEME_CYCLE.indexOf(theme) + 1) % THEME_CYCLE.length];
    onThemeChange(next);
    storeTheme(next);
    applyTheme(next);
    setSavingTheme(true);
    try {
      const updated = await api.updatePreferences({ theme: next });
      onAccountUpdate({ ...account, preferences: updated });
    } catch {
      // Keep the local choice if saving the account preference fails.
    } finally {
      setSavingTheme(false);
    }
  }

  return <aside className={`sidebar ${collapsed ? "is-collapsed" : ""}`} aria-label="Notebooks">
    {collapsed ? <>
      <div className="pane-rail"><button type="button" className="icon-button" onClick={onToggle} aria-label="Show notebooks sidebar" title="Show notebooks"><PanelLeftOpen size={17} aria-hidden="true" /></button></div>
      <footer className="sidebar-footer sidebar-footer--collapsed">
        <button type="button" className="sidebar-appearance" onClick={cycleTheme} disabled={savingTheme} aria-label={`Switch color mode (currently ${THEME_LABELS[theme]})`} title={`Color mode: ${THEME_LABELS[theme]}`}><ThemeIcon size={17} aria-hidden="true" /></button>
        <a className={`sidebar-account ${currentPage === "profile" ? "is-current" : ""}`} href="/profile" aria-label="Profile and settings" title="Profile and settings"><span className="sidebar-avatar" aria-hidden="true">{initials}</span></a>
        <button type="button" className="sidebar-signout" onClick={onSignOut} disabled={signingOut} aria-label={signingOut ? "Signing out" : "Sign out"} title={signingOut ? "Signing out" : "Sign out"} aria-busy={signingOut || undefined}>{signingOut ? <Spinner size="sm" /> : <LogOut size={16} aria-hidden="true" />}</button>
      </footer>
    </> : <>
      <a className="sidebar-brand" href="/workspace" aria-label="RAG Workspace home"><Logo size="sm" /></a>
      <div className="sidebar-heading">
        <div className="section-title">
          <h2>Notebooks {loading ? <Skeleton width={22} height={22} radius={6} /> : <span className="count">{notebooks.length}</span>}</h2>
          <button type="button" className="icon-button icon-button--sm" onClick={onToggle} aria-label="Hide notebooks sidebar" title="Hide notebooks"><PanelLeftClose size={16} aria-hidden="true" /></button>
        </div>
        {loading ? <div className="sidebar-new"><Skeleton height={30} radius={8} /></div> : <div className="sidebar-new"><CreateNotebookDialog onCreate={onNotebookCreated} /></div>}
      </div>
      <nav id="notebooks" aria-label="Your notebooks" aria-busy={loading || undefined}>
        {loading ? <SidebarSkeleton /> : notebooks.map(notebook => <button className="notebook" key={notebook.id} aria-current={selectedId === notebook.id ? true : undefined} onClick={() => onSelect(notebook)}><BookOpen size={17} aria-hidden="true" /><span>{nameOf(notebook)}</span></button>)}
      </nav>
      <footer className="sidebar-footer">
        <button type="button" className="sidebar-appearance" onClick={cycleTheme} disabled={savingTheme} aria-label={`Switch color mode (currently ${THEME_LABELS[theme]})`} title={`Color mode: ${THEME_LABELS[theme]}`}>
          <ThemeIcon size={17} aria-hidden="true" /><span>Appearance</span><small>{THEME_LABELS[theme]}</small>
        </button>
        <a className={`sidebar-account ${currentPage === "profile" ? "is-current" : ""}`} href="/profile" title="Account settings" aria-current={currentPage === "profile" ? "page" : undefined}>
          <span className="sidebar-avatar" aria-hidden="true">{initials}</span><span className="sidebar-account__copy"><strong>{displayName}</strong><small>Profile &amp; settings</small></span>
        </a>
        <button type="button" className="sidebar-signout" onClick={onSignOut} disabled={signingOut} aria-busy={signingOut || undefined}>{signingOut ? <><Spinner size="sm" />Signing out…</> : <><LogOut size={16} aria-hidden="true" />Sign out</>}</button>
      </footer>
    </>}
  </aside>;
}
