/**
 * T021 — the button primitive.
 *
 * Renders a real `<button>`. That is the whole point of the component existing rather
 * than each page styling its own control: `getByRole('button', { name })` keeps matching,
 * the element stays keyboard-operable and form-submitting for free, and the focus ring
 * comes from one place instead of nine.
 *
 * There is no `loading` prop. Every caller in the application already swaps its own label
 * while busy ("Signing in…", "Creating account…"), and that text is what the existing
 * tests assert on — a spinner prop would either duplicate or contradict it. `disabled`
 * covers the rest.
 */

import type { ButtonHTMLAttributes, JSX } from 'react';

import styles from './Button.module.css';

export type ButtonVariant = 'primary' | 'secondary' | 'destructive';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /**
   * `secondary` by default. The primary variant marks the one intentional action per
   * view; making it the default would put three of them on a settings page.
   */
  variant?: ButtonVariant;
}

export function Button({
  variant = 'secondary',
  type = 'button',
  className,
  ...rest
}: ButtonProps): JSX.Element {
  // `type` defaults to 'button', not the HTML default of 'submit'. A button inside a form
  // that submits when nobody asked it to is a bug that reads as a mystery navigation.
  const classes = [styles.button, styles[variant], className].filter(Boolean).join(' ');
  return <button type={type} className={classes} {...rest} />;
}
