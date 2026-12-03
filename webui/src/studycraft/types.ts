export interface Project {
  id: string;
  title: string;
  active_revision: string | null;
  created_at: string;
  updated_at: string;
}
export interface Revision {
  id: string;
  number: number;
  title: string;
  summary: string;
  created_at: string;
  html?: string;
}
export interface GenerationRun {
  id: string;
  status: "running" | "completed" | "failed" | "interrupted";
  error: string | null;
  prompt: string;
  created_at: string;
}
export interface ProjectSnapshot {
  project: Project;
  revisions: Revision[];
  active: Revision | null;
  messages: {
    id: string;
    role: "user" | "assistant" | "system";
    content: string;
    created_at: string;
  }[];
  run: GenerationRun | null;
}
export interface BuilderEvent {
  type: string;
  project_id?: string;
  run_id?: string;
  request_id?: string;
  text?: string;
  message?: string;
  stage?: string;
  data?: unknown;
}
export interface AppState {
  data: Record<string, unknown>;
  version: number;
}
export type ConnectionStatus = "connecting" | "ready" | "offline";
