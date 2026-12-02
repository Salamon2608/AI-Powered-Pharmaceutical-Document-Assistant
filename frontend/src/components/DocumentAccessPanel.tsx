import { useEffect, useState } from 'react';
import { Lock, Globe, Loader2, Check, AlertCircle } from 'lucide-react';
import {
  getDocumentAccess,
  listUsers,
  updateDocumentAccess,
  updateUserUploadPermission,
  type AuthUser,
  type DocumentItem,
} from '../api/client';

interface DocumentAccessPanelProps {
  document: DocumentItem | null;
  onAccessUpdated: (docId: number, accessMode: 'all' | 'restricted') => void;
}

export function DocumentAccessPanel({
  document,
  onAccessUpdated,
}: DocumentAccessPanelProps) {
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [accessMode, setAccessMode] = useState<'all' | 'restricted'>('all');
  const [allowedIds, setAllowedIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [togglingUserId, setTogglingUserId] = useState<number | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Load standard users and current document access rules when document changes
  useEffect(() => {
    if (!document) return;
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      setSavedNotice(false);
      try {
        const [allUsers, access] = await Promise.all([
          listUsers(),
          getDocumentAccess(document!.id),
        ]);
        if (cancelled) return;
        setUsers(allUsers);
        setAccessMode(access.access_mode);
        setAllowedIds(access.allowed_user_ids);
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : 'Failed to load access rules.'
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [document?.id]);

  if (!document) return null;

  // Toggle a single user's checkbox in restricted mode
  const toggleUser = (userId: number) => {
    setSavedNotice(false);
    setAllowedIds((prev) =>
      prev.includes(userId) ? prev.filter((id) => id !== userId) : [...prev, userId]
    );
  };

  // Toggle whether a standard user is allowed to upload documents
  const handleToggleUploadPermission = async (target: AuthUser) => {
    const nextCanUpload = target.can_upload === false;
    setTogglingUserId(target.id);
    setError(null);
    try {
      const updated = await updateUserUploadPermission(target.id, nextCanUpload);
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to update upload permission.'
      );
    } finally {
      setTogglingUserId(null);
    }
  };

  // Persist updated access rules to PostgreSQL
  const handleSave = async () => {
    setSaving(true);
    setError(null);
    setSavedNotice(false);
    try {
      const updated = await updateDocumentAccess(
        document.id,
        accessMode,
        accessMode === 'restricted' ? allowedIds : []
      );
      setAccessMode(updated.access_mode);
      setAllowedIds(updated.allowed_user_ids);
      onAccessUpdated(document.id, updated.access_mode);
      setSavedNotice(true);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to update access.'
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="adm-section adm-access-section">
      <div className="adm-section-header">
        <h2 className="adm-section-title">User Access</h2>
        <span className="adm-meta-tag">
          {accessMode === 'all' ? 'All Users' : `${allowedIds.length} Selected`}
        </span>
      </div>

      {loading ? (
        <div className="adm-access-loading">
          <Loader2 size={14} className="spin" />
          <span>Loading permissions…</span>
        </div>
      ) : (
        <>
          {/* Toggle between All Users and Selected Users */}
          <div className="auth-tabs">
            <button
              type="button"
              className={`auth-tab ${accessMode === 'all' ? 'auth-tab-active' : ''}`}
              onClick={() => {
                setAccessMode('all');
                setSavedNotice(false);
              }}
            >
              <Globe size={13} />
              All Users
            </button>
            <button
              type="button"
              className={`auth-tab ${
                accessMode === 'restricted' ? 'auth-tab-active' : ''
              }`}
              onClick={() => {
                setAccessMode('restricted');
                setSavedNotice(false);
              }}
            >
              <Lock size={13} />
              Selected
            </button>
          </div>

          {accessMode === 'restricted' && (
            <div className="adm-user-checklist">
              {users.length === 0 ? (
                <p className="adm-empty-text">No standard users registered.</p>
              ) : (
                users.map((u) => (
                  <label key={u.id} className="adm-check-row">
                    <input
                      type="checkbox"
                      checked={allowedIds.includes(u.id)}
                      onChange={() => toggleUser(u.id)}
                    />
                    <span>{u.username}</span>
                  </label>
                ))
              )}
            </div>
          )}

          {error && (
            <div className="alert alert-error" role="alert">
              <AlertCircle size={14} />
              <span>{error}</span>
            </div>
          )}

          <button
            type="button"
            className="btn btn-secondary full-width"
            disabled={saving}
            onClick={handleSave}
          >
            {saving ? (
              <>
                <Loader2 size={14} className="spin" />
                Saving…
              </>
            ) : savedNotice ? (
              <>
                <Check size={14} />
                Permissions Saved
              </>
            ) : (
              'Save Access'
            )}
          </button>

          {users.length > 0 && (
            <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #e2e8f0' }}>
              <div className="adm-section-header" style={{ marginBottom: 8 }}>
                <h2 className="adm-section-title" style={{ fontSize: 12 }}>
                  User Upload Permissions
                </h2>
              </div>
              <div className="adm-user-checklist">
                {users.map((u) => {
                  const allowed = u.can_upload !== false;
                  return (
                    <label key={u.id} className="adm-check-row" style={{ justifyContent: 'space-between' }}>
                      <span>{u.username}</span>
                      <input
                        type="checkbox"
                        checked={allowed}
                        disabled={togglingUserId === u.id}
                        onChange={() => handleToggleUploadPermission(u)}
                        title={allowed ? 'Uploads allowed' : 'Uploads restricted'}
                      />
                    </label>
                  );
                })}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
