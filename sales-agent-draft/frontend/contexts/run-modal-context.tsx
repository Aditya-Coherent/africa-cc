"use client";

import { createContext, useContext, useState } from "react";

export interface RunModalContextValue {
  isOpen: boolean;
  selectedMode: string;
  openModal: () => void;
  closeModal: () => void;
  setMode: (mode: string) => void;
}

const RunModalContext = createContext<RunModalContextValue | null>(null);

export function RunModalProvider({ children }: { children: React.ReactNode }) {
  const [isOpen, setIsOpen] = useState(false);
  const [selectedMode, setSelectedMode] = useState("industry_first");

  return (
    <RunModalContext.Provider
      value={{
        isOpen,
        selectedMode,
        openModal: () => setIsOpen(true),
        closeModal: () => setIsOpen(false),
        setMode: setSelectedMode,
      }}
    >
      {children}
    </RunModalContext.Provider>
  );
}

export function useRunModal() {
  const context = useContext(RunModalContext);
  if (!context) throw new Error("useRunModal must be used within RunModalProvider");
  return context;
}
