"use client";

import React from "react";
import { AlertCircle } from "lucide-react";

interface FieldErrorProps {
  id?: string;
  message?: string;
  className?: string;
}

export function FieldError({ id, message, className = "" }: FieldErrorProps) {
  if (!message) return null;
  return (
    <p
      id={id}
      role="alert"
      className={`mt-1.5 text-xs font-medium text-rose-500 flex items-start gap-1.5 ${className}`}
    >
      <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
      <span>{message}</span>
    </p>
  );
}

export function getFieldBorderClass(hasError?: string | boolean): string {
  return hasError
    ? "border-rose-500 focus:ring-rose-500/30 focus:border-rose-500"
    : "border-input";
}
