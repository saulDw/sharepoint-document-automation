import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';

interface Question {
  text: string;
  /** Label of the button that goes ahead. */
  action: string;
}

const ConfirmContext = createContext<((question: Question) => Promise<boolean>) | null>(null);

/** Asks for confirmation. window.confirm is blocked inside a Teams tab. */
export function useConfirm() {
  const confirm = useContext(ConfirmContext);
  if (!confirm) throw new Error('useConfirm needs a ConfirmProvider around it');
  return confirm;
}

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [question, setQuestion] = useState<Question>();
  const answer = useRef<(value: boolean) => void>();
  const dialog = useRef<HTMLDialogElement>(null);

  const confirm = useCallback((next: Question) => {
    answer.current?.(false);
    setQuestion(next);
    return new Promise<boolean>((resolve) => {
      answer.current = resolve;
    });
  }, []);

  const close = (value: boolean) => {
    answer.current?.(value);
    answer.current = undefined;
    setQuestion(undefined);
  };

  useEffect(() => {
    if (question && !dialog.current?.open) dialog.current?.showModal();
  }, [question]);

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {question && (
        <dialog
          ref={dialog}
          aria-labelledby="confirm-text"
          onCancel={(event) => {
            event.preventDefault();
            close(false);
          }}
        >
          <p id="confirm-text">{question.text}</p>
          <div>
            <button className="secondary" onClick={() => close(false)}>
              Annuleren
            </button>
            <button className="primary" onClick={() => close(true)}>
              {question.action}
            </button>
          </div>
        </dialog>
      )}
    </ConfirmContext.Provider>
  );
}
