import { useRef, useState } from "react";
import { Upload } from "@/components/ui/icons";

export interface FilePickerProps {
  accept?: string;
  label: string;
  hint?: string;
  title?: string;
  disabled?: boolean;
  className?: string;
  variant?: "dropzone" | "button";
  onFile: (file: File) => unknown;
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} КБ`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} МБ`;
}

export function FilePicker({
  accept,
  label,
  hint,
  title,
  disabled = false,
  className = "",
  variant = "dropzone",
  onFile,
}: FilePickerProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [picked, setPicked] = useState<string>("");

  function handleFile(file: File | undefined) {
    if (!file || disabled) return;
    setPicked(`${file.name} (${formatSize(file.size)})`);
    void onFile(file);
  }

  const dragHandlers = {
    onDragOver: (e: React.DragEvent) => {
      if (disabled) return;
      e.preventDefault();
      if (!dragging) setDragging(true);
    },
    onDragLeave: () => setDragging(false),
    onDrop: (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      handleFile(e.dataTransfer.files?.[0]);
    },
  };

  if (variant === "button") {
    return (
      <label
        className={`upload file-picker-btn ${dragging ? "is-dragging" : ""} ${className}`.trim()}
        title={title || label}
        {...dragHandlers}
      >
        <Upload size={16} aria-hidden="true" />
        <span>{label}</span>
        <input
          ref={inputRef}
          className="sr-only"
          type="file"
          accept={accept}
          disabled={disabled}
          aria-label={label}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            handleFile(file);
          }}
        />
      </label>
    );
  }

  return (
    <label
      className={`file-picker ${dragging ? "is-dragging" : ""} ${disabled ? "is-disabled" : ""} ${className}`.trim()}
      title={title}
      {...dragHandlers}
    >
      <span className="file-picker-icon" aria-hidden="true">
        <Upload size={18} />
      </span>
      <span className="file-picker-body">
        <strong>{dragging ? "Отпустите файл для загрузки" : label}</strong>
        <small>{picked || hint || "Нажмите или перетащите файл сюда"}</small>
      </span>
      <span className="file-picker-action">{picked ? "Заменить" : "Выбрать"}</span>
      <input
        ref={inputRef}
        className="sr-only"
        type="file"
        accept={accept}
        disabled={disabled}
        aria-label={label}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          handleFile(file);
        }}
      />
    </label>
  );
}
