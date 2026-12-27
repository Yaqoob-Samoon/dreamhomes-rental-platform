import { useEffect, useRef } from 'react';

// Native modal dialogs make background content inert and constrain keyboard focus.
export default function ModalDialog({ label, onClose, className, children, onKeyDown }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    const previousFocus = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    element.showModal();
    document.body.style.overflow = 'hidden';
    return () => {
      element.close();
      document.body.style.overflow = previousOverflow;
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, []);
  return (
    <dialog ref={dialog} aria-label={label}
      onCancel={event => { event.preventDefault(); onClose(); }}
      onKeyDown={onKeyDown} className={className}>
      {children}
    </dialog>
  );
}
