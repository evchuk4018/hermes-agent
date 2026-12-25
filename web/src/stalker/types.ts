export type StalkerTab = "agent" | "chat";

export interface StalkerAttachment {
  id: string;
  name: string;
  sizeBytes?: number;
  kind?: string;
}

export interface StalkerModelOption {
  id: string;
  label: string;
  provider?: string;
}

export type StalkerComposerStatus = "idle" | "sending" | "generating" | "error";

export type StalkerVoiceState = "idle" | "listening";

export interface StalkerSendPayload {
  text: string;
  attachments: StalkerAttachment[];
  modelId?: string;
}

export interface StalkerComposerProps {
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
