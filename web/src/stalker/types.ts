export type StalkerTab = "agent" | "chat";

export interface StalkerAttachment {
  id: string;
  name: string;
  sizeBytes?: number;
  // Present only for a persisted server-owned file reference.
  sessionId?: string;
  kind?: string;
}

export interface StalkerModelOption {
  id: string;
  label: string;
  provider?: string;
}

export type StalkerComposerStatus = "idle" | "sending" | "generating" | "error";

export type StalkerVoiceState = "idle" | "listening";

export type StalkerMessageRole = "user" | "assistant";

export type StalkerMessageStatus = "generating" | "completed" | "error" | "stopped";

export type StalkerProgressStage = "searching" | "reading" | "ready";

export interface StalkerSource {
  id: string;
  title: string;
  url: string;
  description: string;
}

export interface Question {
  prompt: string;
  options: string[];
  selected?: number;
}

export interface StalkerMessage {
  question?: Question;
  id: string;
  role: StalkerMessageRole;
  content: string;
  status: StalkerMessageStatus;
  sources?: StalkerSource[];
  attachments?: StalkerAttachment[];
  progress?: StalkerProgressStage;
  streamed?: boolean;
  taskId?: string;
}

export interface StalkerSendPayload {
  text: string;
  attachments: StalkerAttachment[];
  modelId?: string;
}

export interface StalkerComposerProps {
  textOnly?: boolean;
  value: string;
  onValueChange: (value: string) => void;
  onFocus?: () => void;
  onBlur?: () => void;
  attachments?: StalkerAttachment[];
  onAttach?: (files: File[]) => void;
  onRemoveAttachment?: (attachmentId: string) => void;
  models?: StalkerModelOption[];
  selectedModelId?: string;
  onModelSelect?: (modelId: string) => void;
  active?: boolean;
  sendDisabled?: boolean;
  voiceState?: StalkerVoiceState;
  onVoiceStart?: () => void;
  onVoiceCancel?: () => void;
  status?: StalkerComposerStatus;
  errorMessage?: string;
  onSend?: (payload: StalkerSendPayload) => void;
  onStop?: () => void;
  onRetry?: () => void;
  onRestoreDraft?: () => void;
  enterToSend?: boolean;
  placeholder?: string;
  className?: string;
}
