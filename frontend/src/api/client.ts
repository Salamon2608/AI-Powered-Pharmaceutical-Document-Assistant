// Role names enforced by the FastAPI RBAC backend
export type UserRole = 'super_admin' | 'user';

// Authenticated user profile returned by /api/auth/login and /api/auth/me
export interface AuthUser {
  id: number;
  username: string;
  role: UserRole;
  can_upload?: boolean;
}

// JWT login response payload
export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

// Uploaded document metadata and optional cached summary
export interface DocumentItem {
  id: number;
  filename: string;
  file_type: string;
  char_count: number;
  page_count: number | null;
  has_summary: boolean;
  summary: string | null;
  access_mode: 'all' | 'restricted';
  ocr_used: boolean;
  created_at: string;
}

// Document-level access configuration
export interface DocumentAccess {
  document_id: number;
  access_mode: 'all' | 'restricted';
  allowed_user_ids: number[];
}

// Response from POST /api/documents/{id}/summarize
export interface SummaryResponse {
  document_id: number;
  summary: string;
  cached: boolean;
}

// Saved conversation thread metadata for a document
export interface ChatSession {
  id: number;
  document_id: number;
  title: string;
  created_at: string;
}

// Single Q&A message in a conversation
export interface ChatMessage {
  id: number;
  document_id: number;
  session_id?: number | null;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
}

// Response from POST /api/documents/{id}/ask
export interface AskResponse {
  document_id: number;
  session_id: number;
  answer: string;
  history: ChatMessage[];
}

// Backend health check status
export interface HealthResponse {
  status: string;
  ai_provider: string;
  ai_configured: boolean;
  database: string;
}

// LocalStorage key where the JWT access token is persisted
const TOKEN_KEY = 'pharmsight_token';

// Base URL of the FastAPI backend (empty string uses same-origin Nginx /api proxy)
const API_BASE = (
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'
).replace(/\/$/, '');

export function getStoredToken(): string | null {
  // Read saved JWT token from browser storage
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  // Save or clear JWT token in browser storage
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

function authHeaders(extra: HeadersInit = {}): HeadersInit {
  // Attach Bearer token header to authenticated API requests
  const token = getStoredToken();
  if (!token) return extra;
  return {
    ...extra,
    Authorization: `Bearer ${token}`,
  };
}

async function parseError(response: Response): Promise<string> {
  // Extract human-readable error message from FastAPI JSON responses
  try {
    const data = await response.json();
    if (typeof data?.detail === 'string') return data.detail;
    if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
      return data.detail[0].msg;
    }
  } catch {
    // Ignore non-JSON error bodies
  }
  return `Request failed with status ${response.status}`;
}

export async function register(
  username: string,
  password: string
): Promise<LoginResponse> {
  // Register a new standard user account and store returned JWT token
  const res = await fetch(`${API_BASE}/api/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  const data: LoginResponse = await res.json();
  setStoredToken(data.access_token);
  return data;
}

export async function login(
  username: string,
  password: string
): Promise<LoginResponse> {
  // Authenticate user and store returned JWT token
  const res = await fetch(`${API_BASE}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  const data: LoginResponse = await res.json();
  setStoredToken(data.access_token);
  return data;
}

export async function fetchMe(): Promise<AuthUser> {
  // Verify stored JWT token and fetch current user profile
  const res = await fetch(`${API_BASE}/api/auth/me`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function listUsers(): Promise<AuthUser[]> {
  // Super Admin only: list all standard users for document access assignment
  const res = await fetch(`${API_BASE}/api/auth/users`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function updateUserUploadPermission(
  userId: number,
  canUpload: boolean
): Promise<AuthUser> {
  // Super Admin only: allow or restrict document uploads for a standard user
  const res = await fetch(`${API_BASE}/api/auth/users/${userId}/upload-permission`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ can_upload: canUpload }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function getDocumentAccess(docId: number): Promise<DocumentAccess> {
  // Super Admin only: fetch access mode and allowed user IDs for a document
  const res = await fetch(`${API_BASE}/api/documents/${docId}/access`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function updateDocumentAccess(
  docId: number,
  accessMode: 'all' | 'restricted',
  allowedUserIds: number[]
): Promise<DocumentAccess> {
  // Super Admin only: update which standard users can access a document
  const res = await fetch(`${API_BASE}/api/documents/${docId}/access`, {
    method: 'PUT',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({
      access_mode: accessMode,
      allowed_user_ids: allowedUserIds,
    }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchHealth(): Promise<HealthResponse> {
  // Check PostgreSQL connectivity and AI key status
  const res = await fetch(`${API_BASE}/api/health`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function listDocuments(): Promise<DocumentItem[]> {
  // Fetch all uploaded documents ordered newest first
  const res = await fetch(`${API_BASE}/api/documents`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function uploadDocument(file: File): Promise<DocumentItem> {
  // Super Admin only: send file as multipart/form-data
  const formData = new FormData();
  formData.append('file', file);

  const res = await fetch(`${API_BASE}/api/documents/upload`, {
    method: 'POST',
    headers: authHeaders(),
    body: formData,
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function deleteDocument(docId: number): Promise<void> {
  // Super Admin only: delete a document by ID
  const res = await fetch(`${API_BASE}/api/documents/${docId}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));
}

export async function summarizeDocument(
  docId: number,
  force = false
): Promise<SummaryResponse> {
  // Super Admin only: generate or regenerate structured AI summary
  const res = await fetch(
    `${API_BASE}/api/documents/${docId}/summarize?force=${force}`,
    {
      method: 'POST',
      headers: authHeaders(),
    }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function listChatSessions(docId: number): Promise<ChatSession[]> {
  // Fetch saved conversation threads for the selected document
  const res = await fetch(`${API_BASE}/api/documents/${docId}/sessions`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchHistory(
  docId: number,
  sessionId?: number | null
): Promise<ChatMessage[]> {
  // Fetch messages for a specific chat session (or latest session if omitted)
  const query = sessionId ? `?session_id=${sessionId}` : '';
  const res = await fetch(`${API_BASE}/api/documents/${docId}/history${query}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function askQuestion(
  docId: number,
  question: string,
  sessionId?: number | null
): Promise<AskResponse> {
  // Send user question to AI grounded in the selected document
  const res = await fetch(`${API_BASE}/api/documents/${docId}/ask`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ question, session_id: sessionId ?? null }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}
