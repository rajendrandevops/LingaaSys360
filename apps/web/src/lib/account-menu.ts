/** Bind dismissal only while the account menu is open. */
export function bindAccountMenuDismissal(
  container: Pick<HTMLElement, 'contains'>,
  trigger: Pick<HTMLButtonElement, 'focus'>,
  close: () => void,
  owner: Pick<Document, 'addEventListener' | 'removeEventListener'> = document,
) {
  const onPointerDown = (event: PointerEvent) => {
    if (!container.contains(event.target as Node)) close();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    close();
    trigger.focus();
  };
  owner.addEventListener('pointerdown', onPointerDown);
  owner.addEventListener('keydown', onKeyDown);
  return () => {
    owner.removeEventListener('pointerdown', onPointerDown);
    owner.removeEventListener('keydown', onKeyDown);
  };
}
