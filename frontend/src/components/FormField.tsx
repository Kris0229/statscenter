import { Field } from "@astryxdesign/core/Field";
import type { ReactNode } from "react";

interface FormFieldProps {
  label: string;
  htmlFor: string;
  required?: boolean;
  children: ReactNode;
  className?: string;
}

/** Label + required marker around a control that has no label of its own
 * (native inputs, the score-entry cells). Astryx inputs (TextInput, Selector,
 * NumberInput, …) carry their own label and don't need this. */
export function FormField({ label, htmlFor, required, children, className }: FormFieldProps) {
  return (
    <Field label={label} inputID={htmlFor} isRequired={required} className={className}>
      {children}
    </Field>
  );
}
